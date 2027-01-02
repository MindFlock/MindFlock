# Development guide

## Setup

Python **3.12+** (`.python-version` pins 3.12), managed with **uv**. The package
is a flat layout (`backend/` at the repo root), built with `uv_build`.

```bash
uv sync --group dev --group web   # tests + everything the web UI needs
```

Contributing from outside the team? Read [CONTRIBUTING.md](../CONTRIBUTING.md)
first — there's no CLA, but every commit in a PR needs a `Signed-off-by` line
(`git commit -s`), checked automatically by the DCO workflow.

Dependency groups (`pyproject.toml`): base (`aiohttp`, `tomli`), `dev` (pytest,
pytest-asyncio, pytest-xdist, pytest-timeout, hypothesis, httpx), `engine` (pyperclip, ptyprocess), `web`
(engine + fastapi, uvicorn, segno).

`segno` (pure-Python QR codes) is imported **lazily and optionally**: it renders
the startup banner's mobile-URL QR, the Settings → Your phone QR, and the ntfy
subscribe QR, all through `mobile_access.qr_svg` / `_qr_lines`. Without it
installed, `qr_svg` returns `None`, the API fields that carry it (`GET /api/mobile`,
`GET /api/notify/ntfy` → `qr_svg`) are `null`, and each surface falls back to the
plain URL — a graceful degradation, not a bug to chase. Anything asserting on a QR
should skip when the import fails rather than fail.

External tools the code shells out to: `git`, `tmux`, `uv`, plus the agent
CLI (`claude`) and optionally `gh` (PR create/merge only — pushing is plain
`git push`), `cursor`, `tailscale`, `wt.exe`.

## Dev build alongside the installed app

The desktop shell can run an **isolated dev copy** next to the installed prod
app — its own config/logs/window-state, a red **dev**-badged icon, a
`MindFlock-DEV` wordmark and (on Windows) notifications headed `MindFlock-dev`
rather than by its raw app id, while the server (and your sessions) stays
shared.
Turn it on with `MINDFLOCK_DEV=1` or the `--mindflock-dev` flag:

```bash
MINDFLOCK_DEV=1 npm start      # from electron/ (macOS/Linux; Windows uses PowerShell)
```

It is a no-op in the packaged prod build. Full per-OS instructions, the
fully-isolated (separate-server) variant, and how to pin the dev icon to the
Windows taskbar are in [`electron/README.md`](../electron/README.md).

### Shell ↔ engine skew

The packaged app freezes only four files — `main.js`, `preload.js`, `logger.js`,
`offline.html` — and loads everything else (the whole frontend) from whatever
`mindflock serve` is installed. So the shell and the UI are **separately
versioned at runtime**, in both directions, and anything new on the preload
bridge has to be optional on both sides:

- **New frontend, old shell** — the flag is simply absent. Gate on the
  capability (`mfshell.nativeTitleBar`), never on `platform`/`navigator`, and the
  old shell keeps the layout it was built for.
- **New shell, old frontend** — the common case, since the app updates on its
  own cadence. This one has a **known rough edge**: a new macOS shell hands its
  native traffic lights to an older top bar that reserves no room for them, so
  they paint over that bar's logo / sidebar toggle / theme button until the
  engine is updated (re-running `install.sh` upgrades it in place). No mitigation
  is in the shell today; the fix, if it becomes a real complaint, is a defensive
  `insertCSS` of `#topbar { padding-left: 78px }` on darwin.

### The in-app updater and your editable install

Settings → Updates can make the **server update itself** (`/api/update/*`,
`backend/web/core/self_update.py`). `install_kind()` calls an install
`editable` when the `backend` package that is currently imported lives
*outside* site-packages, and such a checkout **never gets the installer**
(`uv tool install --force` would replace your working tree with a release
build — do not defeat the check). It updates from git instead
(`backend/web/core/dev_update.py`), the same way from Settings, from
`mindflock update` and, with automatic updates on, by itself:

- **What counts as new**: the checkout is on its default branch (the one
  `origin/HEAD` names, else `main`/`master`) and that branch's upstream has
  commits it lacks. The check is `git ls-remote` against your local
  remote-tracking ref, with a `git fetch` only when they differ, at most every
  15 minutes (a **Check again** forces it). No GitHub release lookup.
- **When it updates**: on that branch, nothing uncommitted in tracked files
  (untracked files don't count), not diverged. Otherwise it is quiet — no
  `update.available`, no toast — and Settings says why in one line ("This is a
  development checkout on branch foo. Updates apply when it is on main with
  nothing uncommitted."). Working on a feature branch in the same checkout is
  therefore always safe.
- **No branch checked out** (a detached HEAD — a machine left at a release
  commit by hand) updates too when nothing can be lost: HEAD is an ancestor
  of (or equal to) the default branch's upstream tip, nothing uncommitted in
  tracked files, and a local default branch, if any, is HEAD or behind it.
  The update first attaches the checkout to that branch AT the commit it is
  on (the branch is created there, or fast-forwarded up to HEAD; then HEAD
  points at it — no file moves, nothing is discarded), then fast-forwards as
  above; a rollback puts it back exactly (detached at the old commit, the
  local branch deleted again or where it was). Refused while the default
  branch is checked out in another worktree (moving it would move that
  worktree under its files). Anything else keeps the
  refusal, with one sentence saying what to do ("…is at a commit that is not
  on main; switch it to main (git switch main) to get updates."). The same
  rule lets **Update all my computers** update such a machine: a member that
  runs from a checkout (a `uv tool install -e <checkout>` counts — the code
  runs from the checkout) moves forward on its own branch, and one that
  can't says its own reason instead of "development checkout". From another
  device, a checkout with no branch checked out is attached only when it
  sits exactly on a published release tag (a machine parked on a release);
  any other detached commit may be a deliberate pin, so the fleet leaves it
  and says to run `mindflock update` on that machine, where the full rule
  applies.
- **The update**: `git fetch`, `git merge --ff-only <the fetched tip>`, then
  `uv pip install --python <the server's interpreter> --reinstall-package
  mindflock -e "<checkout>[web]"` (pip when there is no uv) — it adds new
  dependencies and refreshes the install metadata **without removing
  anything**. Never `uv sync`: that removes every package the lock doesn't
  name (the voice models, database drivers, anything you added). Then the
  same restart and health check as a release; when the server doesn't come
  back, the branch is moved back with `git reset --keep <old commit>` (only
  while the tree is still clean — never `--hard`) and the install refreshed
  again. The script re-checks the branch, a clean tree and an unmoved HEAD
  right before it merges.
- **Automatic** (`updates.mode = "auto"`, `mindflock update --auto on`): a
  checkout's update moves files under the running server (and under any
  session using the checkout in place), so it starts at the first minute
  nobody types into a terminal (at most 30 min after it was found) and the
  restart follows at once.
- **The version it reports** comes from the checkout's own `pyproject.toml`
  (`backend/__init__.py`), and its `commit` from `HEAD`, both read at boot —
  so neither goes stale after a pull the way the editable dist-info did.

`mindflock update` and `mindflock restart` act on the server that runs from
**this** install (matched by the hello's `install_id` on any port), so a dev
server on `:9000` beside a release one on `:8765` is never confused for it.

The update path runs the **same step `install.sh` runs** — pick the newest
release (the GitHub releases API's `tag_name`, falling back to the highest
`vX.Y.Z` tag from `git ls-remote --tags` when the API is unreachable or
rate-limited), resolve that tag to a full commit (peeled tags first: an
annotated tag's own ref points at the tag object, not the commit), then `uv
tool install --force --python 3.12 "mindflock[web] @ git+<repo>@<commit>"`.
The two have to stay in step, the `INSTALL_PYTHON` pin included (it is a named
variable in both files); changing one without the other means the installer
and the updater produce different installs. Both accept another ref
(`MINDFLOCK_INSTALL_REF` / `mindflock update --ref`), and `install.sh` warns
when it is not a release tag, because the desktop app installs the release
matching its own version and an engine ahead of it is what the app's
state.json downgrade path trips over. After a successful install `install.sh`
records `~/.mindflock/install.json` —
`{"method":"uv-tool","ref":…,"sha":…,"python":"3.12","at":…}` plus `repo` (or
`path` for `MINDFLOCK_INSTALL_LOCAL`, where `ref` is `local`) — the contract
`mindflock update` reads to follow the same path, detecting the install when
the file is missing. CI's cold-install job asserts the file after installing
the checkout under test.

### Rebuild the bundle in the same commit

`backend/web/static/app.js` and `style.css` are **committed build output**. Any
change under `frontend/src` — including CSS-only tweaks, which are the easiest to
forget — needs `npm run build` in `frontend/` so the regenerated pair lands in
the same commit as the source. The backend tests assert on literals inside those
files, so a stale bundle shows up as a confusing Python test failure. A stale
bundle can also break a feature without failing a test: `POST /api/voice/route`
refuses any dialog answer that comes without phrase timing (it replies
`early`; web-api.md, *An answer begun before its dialog*), so a bundle built
before the desktop sent that timing silently turns off voice approval on the
desktop.

The build also emits the desktop's audio capture module,
`backend/web/static/voice-capture-worklet.js` (from
`frontend/src/lib/voiceCapture.worklet.ts`, named by `vite.config.ts`'s
`worker` entry): commit it with `app.js`. Its `.map`, like
`codetree-worker.js.map`, is gitignored. The phone's
`backend/web/static/mobile-capture-worklet.js` is **not** build output — it is
hand-written beside `mobile.js` and served as it is, under its own name so a
build never overwrites it.

## Pre-commit hooks

Shared, deterministic hooks live in `.pre-commit-config.yaml` (black,
detect-secrets against `.secrets.baseline`). Opt in once per clone:

```bash
uv run pre-commit install
```

Agent workspaces get this automatically — workspace provisioning runs
`pre-commit install` whenever the config file is present.

Two conventions to know:

- **Hooks that modify files fail the commit on purpose.** If black
  rewrites something, the commit stops so you can review; re-stage
  (`git add -u`) and run `git commit` again — the second attempt passes.
  This is standard pre-commit behavior, not a quirk of this repo.
- **CI enforces the same checks incrementally.** The `format` job runs
  `black --check` only on files a PR touches (the tree predates formatting
  enforcement, so files converge as they're edited).
- **Running the test suite from a git hook is safe, but only because of an
  import-time scrub.** git exports `GIT_DIR` / `GIT_INDEX_FILE` (and in a
  linked worktree an absolute `GIT_DIR=<repo>/.git/worktrees/<name>`) to
  every hook. `tests/conftest.py` deletes every repo-redirecting `GIT_*`
  variable from `os.environ` at import, before collection; the per-test
  `_isolate_git_config` fixture clears them again. A test helper that runs
  git must build its `env=` when it is called, never as a module-level
  `dict(os.environ, ...)`, and a hook or wrapper that runs pytest should
  `env -u GIT_DIR -u GIT_INDEX_FILE -u GIT_WORK_TREE …` first. See Known
  issues #10 for what happens otherwise.

Refresh the secrets baseline after intentionally adding something
high-entropy. Use the **same** exclude regex the hook scans with
(`.pre-commit-config.yaml`'s `detect-secrets` `exclude:`), so a regenerated
baseline matches what gets checked:

```bash
uvx detect-secrets scan --exclude-files '^(uv\.lock|\.gitnexus/|.*\.lock)$' > .secrets.baseline
```

## Versioning & releases

The release version lives in **three** manifests that must never disagree:
`pyproject.toml`, `electron/package.json`, and `frontend/package.json`
(`backend.__version__` reads the Python one back from installed metadata at
runtime). `scripts/bump-version.py` is the **single writer** of all three —
editing them by hand is how they drift.

```bash
python3 scripts/bump-version.py 0.1.4     # set an explicit MAJOR.MINOR.PATCH
python3 scripts/bump-version.py patch      # or bump major|minor|patch
python3 scripts/bump-version.py --check    # verify the three agree (CI guard)
```

Writing a version also rolls the CHANGELOG `[Unreleased]` heading into a dated
`[<version>]` section. The script is stdlik-only.

CI enforces this in a dedicated **`versions`** job (`.github/workflows/ci.yml`):
every push runs `bump-version.py --check` so a drifted manifest fails the
build, and a **tag push** additionally runs `--check --expect <tag>`, so a
`v0.1.4` tag pushed against `0.1.3` manifests fails rather than shipping a
mislabelled release. `.github/workflows/release.yml` runs the same guard as
its first step.

One pin in `frontend/package.json` is load-bearing beyond the version:
**`@vitejs/plugin-react` must stay ≤ 5.x** while the project pins vite 6. The
plugin's v6 imports `vite/internal`, which only exists in vite 8 — bumping it
breaks `npm ci` resolution *and* crashes `vite build` on config load, taking the
whole frontend build with it. Bump the plugin and vite together or not at all.

### Cutting a release

First, if you touched `electron/build/installer.nsh` or the electron-builder
config, dry-run the desktop matrix — the NSIS script and the macOS universal
build only compile on their own runners, and a tag makes the result public:

```bash
gh workflow run release.yml        # builds all three, publishes nothing
gh run watch                       # installers land as run artifacts
```

Then, on a branch — `main` requires a pull request (the **Safe-main** ruleset),
and a release commit is not an exception to that:

```bash
git switch -c release/<version>
python3 scripts/bump-version.py <version>   # manifests + CHANGELOG
$EDITOR CHANGELOG.md                        # fill in the new section
$EDITOR frontend/src/whatsNew/releases.ts   # the What's new entry (below)
git commit -sam "Release <version>"         # -s: every commit needs a DCO sign-off
git push -u origin release/<version>
gh pr create --base main --title "Release <version>"
# merge it once CI is green, then tag the merged commit:
git switch main && git pull --ff-only
git tag -a v<version> -m "Release <version>"
git push origin v<version>
```

**What's new.** Add a `frontend/src/whatsNew/releases.ts` entry for the tag
(newest first): a headline and 4–6 features, each one or two plain sentences
in the words of `docs/vocabulary.md`, with an optional "Show me" action.
`big: true` pops it for everyone who updates; `big: false` only lists it under
"Also in this release". `tests/unit/test_whats_new.py` fails a minor or major
release whose version is newer than the newest entry (patch releases may skip
one); an entry may be written ahead of the release — it shows only once the
running version reaches it. See `docs/vision/whats-new.md`.

`gh` is the convenience path, not a requirement — every step above is either
plain git or a button on github.com. Without `gh`, open the PR in the browser
(the push prints a "create a pull request" URL, or use
`https://github.com/MindFlock/MindFlock/compare/main...release/<version>?expand=1`)
and, for the dry run, hit **Run workflow** on release.yml in the Actions tab.
The tag itself is `git push origin v<version>` either way.

Two things that reject a direct push here, both by design:

* **Safe-main** (`main`) requires a pull request. Owner/admin bypass exists, so a
  direct push *succeeds silently* — which is exactly why the flow above is
  written out: a release commit gets the same CI-on-a-PR treatment as any other.
* **Safe-release-tags** (`refs/tags/v*`) restricts *creation*, so the tag push
  also lands on bypass. Push the tag only after the PR is merged, so the tag
  names a commit that actually passed review.

The local **leak-guard** (`.git/hooks/pre-push`, untracked) is happy with both:
it passes any ref whose history is rooted in the squashed `main` and blocks
anything else, so a release branch and its tag need no `--no-verify`. If it
refuses something you believe is fine, check the roots it prints rather than
reaching for the override.

The tag push runs `release.yml`, which publishes to one GitHub release:

| Asset | Built by | Notes |
|---|---|---|
| `mindflock-<v>-py3-none-any.whl`, `.tar.gz`, `SHA256SUMS` | `uv build` on Linux | The wheel is smoke-installed before publishing. |
| `MindFlock-Setup.exe` (+ `.sha256`) | electron-builder, Windows runner | NSIS (`electron/build/installer.nsh`): no WSL requirement; the app installs its engine natively on first launch with the bundled `install.ps1`, and the uninstaller tears down a native engine and/or a WSL one. |
| `MindFlock.dmg` (+ `.sha256`) | electron-builder, macOS runner | Universal (arm64 + x64). |
| `MindFlock.AppImage` (+ `.sha256`) | electron-builder, Linux runner | |

The three desktop filenames carry **no version on purpose**: the README's
download buttons use
`https://github.com/MindFlock/MindFlock/releases/latest/download/<name>`,
which GitHub resolves only for an exact filename. They're set by
`artifactName` in `electron/package.json` — renaming one silently breaks the
front-page buttons, so change the README in the same commit.

Desktop builds have **no paid signing cert** (no Developer ID / Authenticode),
so Gatekeeper and SmartScreen still warn on first launch. `fail-fast: false`
keeps one OS's failure from cancelling the others — a release missing one
installer beats a release missing all three.

The macOS build *is* signed, but with a **free self-signed certificate**. That
does nothing for Gatekeeper; its job is to give the app a stable code identity
so macOS TCC remembers folder-access grants instead of re-prompting on every
launch (an unsigned app has no identity to attach the grant to). Mint the cert
once with [`scripts/make-mac-selfsigned-cert.sh`](../scripts/make-mac-selfsigned-cert.sh)
and store its output as the `MAC_CSC_LINK` / `MAC_CSC_KEY_PASSWORD` repository
secrets; `release.yml` passes them to electron-builder as `CSC_LINK` /
`CSC_KEY_PASSWORD`. **Keep the same cert across releases** — regenerating it
changes the identity and resets every user's remembered grant. When the secrets
are absent (forks, or before they're set) the matrix falls back to
`CSC_IDENTITY_AUTO_DISCOVERY=false` and builds unsigned rather than failing.

A Gatekeeper-clean, notarized dmg still needs a paid Developer ID; that remains
a TODO. Signing config lives in `electron/package.json` (`mac`) and
`electron/build/entitlements.mac.plist`.

## Project layout

```
backend/
├── cli.py / init_wizard.py  # the `mindflock` CLI + the guided first run (`init`, `serve --setup`)
├── doctor.py             # dependency preflight (+ --fix install plans)
├── cmd/                  # Go-style command executor (mockable)
├── config/               # ~/.mindflock config.json + state.json (Go byte-compatible) + settings.py (the web settings store)
├── log/                  # Go-style file logger ({tempdir}/mindflock.log)
├── mcp/                  # the MindFlock MCP stdio server (54 tools + 10 peer-only tools; stdlib only)
├── peer/                 # peer links: invites, pinned-key TLS, relay/tunnel, sandboxed shared folder
├── providers/            # coding-agent CLI abstraction + pricing + usage history (+ mcp_attach.py)
├── session/              # Instance lifecycle
│   ├── git/              #   worktrees, diff, commit/push
│   ├── tmux/             #   tmux sessions, PTY, resize handling
│   └── provisioned.py    #   workspace provisioning + launcher
├── ticket_ingestion/     # the ticket / PR-review / issue ingestion pipeline (Shortcut, Jira, Linear, GitHub Issues, Asana)
└── web/
    ├── server.py         # FastAPI app assembly: routes, background loops, terminal WS
    ├── routes/           # route groups split out of server.py (one APIRouter per module)
    ├── core/             # one module per concern: engine, terminal (PTY↔WS),
    │                     # git_ops, agent_state, agent_sessions, snapshot,
    │                     # session_stats, budget, usage_api, mobile_access, …
    ├── addons/           # addon framework + ticket ingestion, assistant, settings, doctor,
    │                     # connections, templates, notify, fleet, onboarding, dbclient, traffic
    ├── static/           # COMMITTED build output of frontend/ (app.js, style.css) + mobile UI
    └── run.py / run.sh   # launchers (local by default, tailscale opt-in; QR banner)

frontend/                  # the web UI source: React + TypeScript, built by Vite
├── src/                  #   components/, lib/, state/, styles/; tests in src/__tests__/ (vitest)
├── vite.config.ts        #   `npm run build` writes backend/web/static/
└── vitest.config.ts      #   `npm test`

electron/                  # the desktop app: main.js, preload.js, offline.html, logger.js
├── tray/                 #   tray / overlay icons + make-icons.js (tray.js, presence.js: tray, keep awake, badge)
└── build/                #   installer.nsh (Windows: engine teardown on uninstall), entitlements

tests/{unit,property,integration}/
scripts/                   # bump-version.py, check-bundle-fresh.sh, quickstart-verify.sh,
                           # list_workflows.py (Shortcut workflow/state ids), make-mac-selfsigned-cert.sh
docs/                      # this documentation
```

## Running tests

```bash
uv run pytest                       # everything
uv run pytest tests/unit -q         # just unit
uv run pytest tests/property -q     # hypothesis property tests
```

Run with the web auth gate **off**: `CS_WEB_MODE` unset and `MINDFLOCK_AUTH=0`
in your shell, or the API-contract tests 401. `tests/conftest.py` isolates the
settings store per test and clears `GH_TOKEN`/`GITHUB_TOKEN` for each one (an
ambient token would make every session launch "connected" and carry the git
credential-helper overlay); a test that needs the gate on sets
`MINDFLOCK_AUTH_TOKEN`/`CS_WEB_MODE` itself.

Pytest config lives in `pyproject.toml` (`testpaths=["tests"]`,
`asyncio_mode="auto"`). `tests/conftest.py` adds the repo root to `sys.path`
(so the top-level `backend` package imports without a pip install) and
redirects `tempfile` + `MINDFLOCK_ASSISTANT_DIR` into pytest's tmp dir so tests
never touch your real caches — important because the pipeline's testmon
refresher re-runs suites automatically. It also moves the exit-marker folder
(`terminal._EXIT_MARKER_DIR`, fixed at import from the real home) there. A
launch that names the person's real `~/.mindflock`, `~/.mindflock-assistant`,
`~/MindFlock` or `~/.claude*` folders is refused, and its test fails. The check
sits at the doors each launch has to pass, not on the names that build it:
every tmux argv (`mux._check`, reached by `mux.run` and `mux.popen`;
`osflags.tmux_run` and `tmux_exec`, which run tmux on POSIX without the
session engine) and the write of a provisioned launcher script
(`scratch.write`). A new way to start tmux that goes around these doors
goes unchecked. A test that
starts agents in tmux takes a `tests/scratch_tmux.ScratchTmux` for
`TMUX_TMPDIR` and closes it at teardown: every tmux server with its socket
in that folder is killed by its full path and the folder removed, and a
guard process does the same when the run is killed outright.

### One command for a change: `scripts/check.py`

```bash
uv run python scripts/check.py              # what you changed since the base
uv run python scripts/check.py --dry-run    # which tests and checks, and why
uv run python scripts/check.py --workers 2 backend/tailscale_cli.py
```

It takes the files you changed (commits since the branch's upstream, else
`origin/main`, else `main`, plus staged, unstaged and new files; `--base`
picks another), finds the tests that cover them and runs them side by side,
with as many workers as free memory allows (about one per 1.2 GB, at most 4):

- **pytest** over the test files that import a changed module, are named
  after it (`test_<module>*.py`), or name a changed file (a script, the phone
  page, a frontend file the Python suite reads), plus every changed test;
- **vitest** over the page tests that import or read a changed frontend file;
- **black** on the changed Python files, **tsc** for frontend code, the
  **words** lint, **docs** (`docs/llms.txt`) and the **schemas** when docs or
  the backend changed, and the **bundle** check when `frontend/src` changed.

An ordinary change takes well under two minutes. A change to something every
test leans on (`tests/conftest.py`, `pyproject.toml`, the vitest config) is
named with the full command to run before merging. It is the quick check,
not CI: CI still runs everything.

### Parallel runs (what CI does)

A plain `uv run pytest` is **serial** — that is what the run-tests hook and
most quick local runs use, and it stays that way. The `dev` group also ships
`pytest-xdist`, which does nothing until you pass `-n`, and `pytest-timeout`,
which fails any one test that runs past 300 s (`timeout` in `pyproject.toml`,
local runs too, so a hang fails in minutes instead of holding a run for hours;
`--timeout=N` overrides it, `--timeout=0` turns it off):

```bash
uv run pytest -n 4 --dist worksteal              # the suite on 4 workers
uv run pytest -n auto --dist worksteal --timeout=300   # exactly what CI runs
```

`-n auto` is one worker per core (4 on `ubuntu-latest`, 3 on
`macos-latest`); `PYTEST_XDIST_AUTO_NUM_WORKERS` caps it on a memory-tight
machine (each worker imports the whole server: a few hundred MB apiece). `worksteal`
lets idle workers take queued tests from busy ones, so the slowest module
(`tests/integration/test_fleet_e2e.py`, ~70 s) doesn't leave three workers
idle at the end. Measured on an 8-core WSL box: serial ~820 s, `-n 4` ~205 s.

Parallel-safety rules the suite already follows, which a new test must too:

- **Parametrize ids must be deterministic.** Every xdist worker collects the
  suite itself and they must agree on every node id. A `bytes`/`str` param's
  default id is its value, so a param built from `os.urandom`, a random
  websocket mask or a timestamp needs explicit `ids=` (see
  `tests/unit/peer/test_relay.py`). Check with two collections under different
  hash seeds: `PYTHONHASHSEED=1 uv run pytest --collect-only -q` vs `=2`.
- **Everything on disk goes under `tmp_path`** (the autouse fixtures in
  `tests/conftest.py` already point every `~/.mindflock` store there).
- **A real tmux server gets its own socket** — `-L mf-<uuid>`, or a short
  `-S` path / `TMUX_TMPDIR` under `/tmp` named per test or per pid (macOS
  `tmp_path` is too long for a unix socket) — and never `kill-server` on the
  default one.
- **A scratch MindFlock ends with the process that started it**, even a
  killed one. `mfpreview.sandbox` and `tests/e2e/_server.py` arm a
  `scripts/mfpreview/guard.py` Guard once their socket and folders exist.
  It is a small process outside the test's process tree that holds a pipe
  from the test. If that pipe closes without `done` (SIGKILL, a memory
  reaper), the guard ends the server's process group and the tmux server by
  its socket, and removes the scratch folders. A harness of your own that
  starts a server or tmux does the same: `Guard(socket, dirs)`,
  `.watch(pgid)`, `.done()` at the end of its stop.
- **Ports come from the kernel** (`bind(("127.0.0.1", 0))`), never a fixed
  number.

### How CI runs the suite

`.github/workflows/ci.yml`. The checks are named `test (ubuntu-latest)` and
`test (macos-latest)`; native Windows is the separate `test-windows` job,
below:

| Event | Ubuntu | macOS |
|---|---|---|
| pull request | full suite, in 6 parts side by side | the platform-sensitive slice in `tests/macos_pr_tests.txt` |
| push to `main`, tag | full suite, in 6 parts | full suite |
| nightly (07:17 UTC), `workflow_dispatch` | full suite, in 6 parts | full suite |

**Linux runs in parts.** One runner took ~39 min for the whole suite. Now
`test-linux` runs six parts on six runners at once (`test (ubuntu-latest,
part K/6)`), each a set of whole test files that `scripts/check_parts.py`
plans from `tests/durations.json` (seconds per file, so the parts take about
as long as each other). Beside them, `test-collect` lists every test id. The
required check, `test (ubuntu-latest)`, is the job that needs them all: it is
green only when every part passed AND `check_parts.py verify` finds that the
parts together ran exactly the collected tests, none missing and none twice.
A new test file is planned at once (it weighs the median until it has
seconds of its own); when the parts drift apart, download the
`durations-json` artifact of a recent run and commit it as
`tests/durations.json`. To run one part locally the way CI does:

```bash
uv run pytest -n 2 $(python3 scripts/check_parts.py plan --part 2/6 --exclude tests/e2e --show)
```

The journeys run the same way, in six parts (`e2e journeys (part K/6)`)
and one job under the old name, `e2e journeys (headless Chrome)`, that checks
every journey ran once. The live round runs beside them in two parts (`live
round (headless Chrome, part K/2)`): part 1 names two of its rounds, part 2
runs the rest. The run's wall is its slowest job: keep every part near 8
minutes (PR 639's run: e2e parts 13 to 17 min, Linux parts 8 to 12, the live
round 13, before the split).

Serially, the Ubuntu job took ~14 min and macOS ~23 min — and hosted macOS
runners are scarce enough that a PR's macOS job often sat queued until GitHub
gave up ("not acquired") and showed it cancelled. Almost all of the suite is
platform-neutral Python, so a PR now runs on macOS only the tests whose
behaviour can differ there (real tmux, PTYs, `sys.platform` branches, sockets
and the seatbelt sandbox, process spawning, git worktree paths, installers,
and every file that has ever failed on macOS alone); `main`, the nightly run
and a manual dispatch still run all of it. Add a test file to
`tests/macos_pr_tests.txt` when it touches any of that. Run the slice locally
with:

```bash
uv run pytest -n 4 $(sed 's/#.*//' tests/macos_pr_tests.txt | sort)
```

Keep each directory's paths together in that file (CI sorts it anyway):
pytest 9 drops a directory's `conftest.py` for a file passed after another
directory's file that itself followed one from the first, so
`peer/a.py unit/b.py peer/c.py` runs `c.py` without the peer fixtures.

**When GitHub gives no macOS runner.** Hosted macOS runners run short: a
`test (macos-latest)` job can sit queued about 15 minutes and end
*cancelled* with no step run and the annotation "The job was not acquired
by Runner of type hosted even after multiple attempts". Nothing failed; no
other job cancelled it (it is alone in its matrix, `fail-fast: false`).
Rerun it by hand: the run's page on GitHub, **Re-run jobs › Re-run failed
jobs**, or

```bash
run=<run id>   # gh run list --workflow CI --branch <branch>
job=$(gh run view "$run" --json jobs -q '.jobs[] | select(.name == "test (macos-latest)") | .databaseId')
gh run rerun "$run" --job "$job"
```

A rerun keeps the job's name, so a required `test (macos-latest)` turns
green on it; the other jobs' results stand.

*Not automated yet.* The design, for when the owner wants it: a workflow
on `workflow_run` (CI, completed) with `actions: write` and `checks: read`
that reads the run's jobs, finds `test (macos-latest)` concluded
*cancelled*, reruns it with `gh run rerun <run> --job <id>` only when its
annotation says "was not acquired" (never a run a newer push superseded),
and stops after the run's second attempt. It checks out nothing and runs
no pull-request code. `workflow_run` starts only from the default
branch's copy, so it can be proven only once it is on `main`.

**Native Windows** has a job of its own, `test (windows-latest)`, so the
matrix above is not slowed down: an import smoke (`backend.cli`,
`backend.web.server`), the Windows tests (`tests/unit/test_winmux*.py`,
`test_windows_*.py`, `test_web_native_windows_paths.py`,
`test_doctor_windows.py`, `test_install_ps1.py`,
`test_electron_native_windows.py`), the desktop app's `node --test`, and a
cold `install.ps1 -Source <checkout> -NoPathUpdate` in Windows PowerShell 5.1
into a fresh profile that ends on `mindflock doctor` and asserts its Windows
rows (Git for Windows, the session host, Python). To try `install.ps1` on a
real Windows box without touching your own install, point `USERPROFILE`,
`HOME`, `MINDFLOCK_HOME`, `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR` at scratch
folders and pass `-Source <checkout> -NoPathUpdate`; `-DryRun` prints the
`winget`/uv installs it would run instead of running them.

Every CI job has a `timeout-minutes`, and the test step passes
`--timeout=300`, so a hang fails with the stuck test's traceback rather than
burning a runner for hours. A new push to a PR cancels that PR's
still-running checks (the workflow's `concurrency` group); pushes to `main`
are never cancelled.

The reply-watch loop (`server._reply_watch_loop`) is off under pytest:
`server._REPLY_WATCH_LOOP_ENABLED` defaults to `None`, meaning "on except
under pytest", because `server.ENGINE` there is your real `state.json`. A
test that exercises the loop sets it `True` and isolates `ENGINE` itself.

### Journey tests

`tests/e2e` drives the real UI — the committed bundle, served by a real
server with a stub `claude` on `PATH` (the cold-install job's stub, so no
credentials) — in a headless system Chrome, and asserts on what a user sees:
the first-run setup card, Ctrl+N → a session row with a terminal, ✕ → Recently
closed → Reopen, Settings → Connections, and the Ctrl+W guard with the
palette open. Each test boots its own server into a scratch `$HOME` with its
own tmux server (never the default socket), on a free port, with
`CS_CURSOR_AUTOADOPT=0`. They are opt-in — a plain `pytest` skips them — and
need Chrome plus the `playwright` package from the dev group (`MINDFLOCK_E2E=1`
also opts a run in):

```bash
uv run pytest tests/e2e -q            # ~30 s for the five journeys
MINDFLOCK_E2E_SHOTS=1 uv run pytest tests/e2e -q   # keep every screenshot
```

A failing journey leaves `screenshot.png`, `server.log` and
`page-errors.txt` under `tests/e2e/_artifacts/<test>/` (gitignored); the
`e2e` CI job uploads the same directory. That job is non-blocking
(`continue-on-error`) for now and not in the required set — read a red run,
it is not a gate yet. Known expected failure: `test_shortcuts_guard` is
`xfail(strict=False)` until Ctrl+W is guarded while the command palette is
open; it flips to a pass by itself when that lands.

### Update rehearsal

`scripts/update_rehearsal.py` checks, on Linux/WSL, that updating a real
0.24.0 install to this checkout loses nothing and starts nothing by itself. It
also checks that going back to 0.24.0 and forward again works. Each part
builds scratch "computers" in a short `/tmp/mfup-XXXX` folder. Every computer
has its own home, settings file, tmux socket and uv tool folder, and they all
share one spare port on 127.0.0.1/.2/.3. Agents are stubs that log every
start and every keystroke. Nothing touches `~/.mindflock`, `~/.claude`, ports
9000/8765 or your tmux server.

```bash
uv run --group dev --group web python scripts/update_rehearsal.py --part home   # ~4 min
uv run --group dev --group web python scripts/update_rehearsal.py --part back   # ~3 min
uv run --group dev --group web python scripts/update_rehearsal.py --part mixed  # ~3 min
uv run --group dev --group web python scripts/update_rehearsal.py --json /tmp/t.json  # all three
```

- **home** installs v0.24.0 with its own `install.sh` and fills it through
  its API: sessions in each state, routes, schedules, to-dos, accounts, a
  ticket source, settings, a database connection, a paired computer and a
  phone. It records everything, updates the way `mindflock update` does and
  compares the result: the same items with the same meaning, the same tmux
  panes, no new agent starts or prompts beyond one schedule that falls due
  during the update, no git movement, the same secrets, 0600 kept, and the
  phone and the paired computer still get in. Four `control:` steps prove
  that the comparisons can fail.
- **back** runs 1.0 → `update --auto off` → `update --ref v0.24.0` → 0.24's
  own `update` on one home, and reports what 0.24 drops (docs/moving-to-1.0.md
  "Going back to 0.24").
- **mixed** pairs 0.24 and 1.0 computers both ways and checks the session
  lists, opening and typing, settings sync, placement and moving a session.

**What is simulated.** The update is the real `backend/cli_update.py`
(`uv tool install --force` of a git commit, install.json, `POST
/api/server/restart`), with two differences. The "latest release" answer is
patched in the process, and the release repo is a local bare repo. That repo
holds `v0.24.0` and `v1.0.0` (= this checkout's working tree), so nothing is
fetched from GitHub. Each step prints PASS/FAIL with its evidence.
`tests/integration/test_update_rehearsal.py` runs one part per test. It
skips with a reason when the `v0.24.0` tag is missing (a shallow clone), and
`MINDFLOCK_SKIP_E2E=1` skips it.

### Benches

`tests/bench/` holds measurement scripts, not tests: pytest's
`testpaths=["tests"]` still skips them (no `test_` prefix, no `__init__`),
and CI never runs them. `voice_bench.py` synthesises ~50–80 command phrases
with piper and runs them through a real streaming recogniser, reporting the
control-word hit rate, WER and the pass / `/end` percentiles behind the
numbers quoted in `web-api.md`. It needs the local models' packages
(faster-whisper, piper, numpy), which the dev venv lacks, so run it with the
installed tool's interpreter, on an idle box if the timings are to mean
anything:

```bash
PYTHONPATH=$PWD ~/.local/share/uv/tools/mindflock/bin/python \
    tests/bench/voice_bench.py --configs base.en+small
```

A config is `<fast model>+<final model>` (`off` for no accurate pass), plus
`+nohints` (no vocabulary hints anywhere) or `+fasthints` (the voice words
also lead the fast tier's prompt), plus knobs that each set one module
constant for that config only: `+beam<N>` (`speech.STREAM_BEAM`), `+vocab`
(`speech.STREAM_VOCAB` = the control words), `+la<N>`
(`speech_stream.AGREE_PASSES`) and `+old` (the pre-cycle-6 merge:
`PROMPT_IN_WINDOW` on, `MATCH_TEXT_FIRST` off) — e.g.
`--configs base.en+small,base.en+small+old,base.en+small+la3`. Besides the
control-word hits, WER and pass / finish percentiles it reports **first
p50/p90** (when the first word would be typed, from the clip's start, on a
simulated client clock), **extra ctl** (phrases whose fast words hold more
control words than were said, or a word three times running — what a
vocabulary prompt risks) and **errors** (fast passes that raised; a failed
pass is counted and the chunk waits for the next, the run goes on). Other
options: `--phrases N`, `--seed`, `--tail-quiet N`, `--save DIR` (the WAVs),
`--misses`, `-v`.

### Soak test

`scripts/soak.py` answers one question: does one server with many sessions
level off over hours, or does something grow? It boots one sealed scratch
server (the preview's isolation from `scripts/mfpreview/`: its own home under
`/tmp/mfsoak-XXXX`, its own tmux socket, a spare port, stub agents, no login),
makes `--sessions` stub sessions and runs a working day on them: a third
working and printing a line every 2 s, a sixth asking, a third idle, a sixth
put to sleep and woken; roles rotate, prompts are sent, worktree files change,
a session is closed and another made every ~5 min, a two-stop route flies on
an idle session every ~8 min and a scheduled route (`*/15 * * * *`) starts
sessions by itself. Two browser-like clients poll what the page polls
(`BROWSER_POLLS` in the script, read from `frontend/src`, at the page's pace)
with the events and terminal websockets open, reconnecting and reloading now
and then; a phone-like client polls what `/m` polls and answers asks.

```bash
uv run --group dev --group web python scripts/soak.py --quick       # ~1 min: the script works
uv run --group dev --group web python scripts/soak.py --minutes 120 --json /tmp/soak.json
uv run --group dev --group web python scripts/soak.py --minutes 25 --warmup 10 --tracemalloc --json /tmp/tm.json
```

Every 30 s it samples the server's RSS / PSS / private memory, its child
processes, the tmux server and the agents under it, open files by kind,
sockets by TCP state, threads by name, asyncio tasks by coroutine, the event
loop's delay, CPU, the scratch home by folder, log sizes and the p50 / p95 of
every call the clients make. Tasks, threads and loop delay come from a probe
in the launcher the script writes into the scratch dir (it wraps
`uvicorn.Server.serve` and answers on a unix socket); no product code is
involved. `--tracemalloc` is a separate, shorter run: it diffs allocation
sites between the end of the warm-up and the end. Tracing every allocation
keeps the server near one full core, so in that run the latency, loop and CPU
rows read "traced" instead of a verdict; only its memory and allocation sites
count.

The judge skips `--warmup` (20 min), fits the last hour of each series with a
Theil–Sen slope (one GC spike barely moves it) and calls it "levels off" when
the slope is within the series' bound (`BOUNDS` in the script, each with its
reason: e.g. memory 6 MB/h or 1 %/h, counts 1.5/h or 2 %/h, latency 15 ms/h
or 10 %/h). `tests/unit/test_soak_script.py` feeds it growing series to prove
it says "GROWS". The run re-executes itself in `systemd-run --user --scope -p
MemoryMax=6G` at nice 10 where it can, stops by itself when the machine has
under 2 GB available, and removes its scratch dir, server, tmux server and
agents at the end, also on Ctrl-C. Not covered by the stubs: real agent CLIs
and their MCP servers, the ticket pipeline, auto-sleep / auto-close /
worktree GC (off in every sealed server), peers and the tailnet.

Files that grow by design, and their caps: `scrollback/*.txt` 512 KB per
session, deleted with it (`core/scrollback_store.py`); `logs/memory.jsonl`
rotates at 5 MB with one old copy (`core/memory_watch.py`); finished routes
keep the last 200 (`core/flights.py` `KEEP_FINISHED`); the tmux server's
memory follows pane history, `history-limit` 10000 lines per pane
(`session/tmux/tmux.py`). Each Claude worktree's local settings file is
~380 KB because the red-zone guard source is inlined into three hook
commands; it is a fixed size and goes with the worktree.

### Test map

| Area | Files |
|---|---|
| Engine: instances, storage, worktrees, tmux | `test_worktree_ops`, `test_storage_contract`, `test_tmux_naming`, `test_state` |
| Launch behavior (golden files) | `test_launch_parity` (compares generated launchers to `tests/unit/data/*.golden.sh`), `test_provider_framework`, `test_claude_provider` |
| Providers: pricing, usage | `test_pricing`, `test_usage_history` |
| Web: routes, git ops, terminal, addons | `test_route_precedence`, `test_git_ops`, `test_terminal_extras`, `test_scroll_speed`, `test_addons`, `test_frontend_slots`, `test_cursor_window`, `test_webui` |
| Pipeline: config, state, scan, validate | `test_config`, `test_state`, `test_backfill`, `test_filter`, `test_ticket_providers` (provider-level fetch/filter rules), `test_ticket_validator`, `test_logging_config` |
| Pipeline: provisioning + launch | `test_environment_provisioner`, `test_session_runner`, `test_orchestrator`, `test_clarification`, `test_workspace_cleanup` |
| PR flow | `test_pr_pipeline` |
| Property (hypothesis) | backfill ordering, prompt construction, validation-with-context, assignee filter, timestamp persistence |
| Integration | `test_claude_runner` (async ClaudeCodeRunner) |
| UI preview isolation | `test_preview_sandbox` (tmux wrapper, env allowlist, refusals, stub agent, scenario tables), `integration/test_preview_isolation` (boots a real preview against a faked home + fake tmux sockets) |
| Frontend (vitest) | `frontend/src/__tests__/*.test.ts(x)` — the pure logic modules (layout, diff, keymap, ordering, stage, format, barDefs, usageModel, sessionLabel, shell, intakeQueue, prefsSync, queueDnd, …) |

`test_tailnet_trust` stubs `tailnet_trust._whois_uncached` and
`_proc_socket_uid` (no real `tailscale` or `/proc` lookups), and clears the
module-level whois cache between tests with `tailnet_trust.clear_cache()`. A
new test that exercises the auth gate with trusted logins set must do the
same, or a cached answer from an earlier test leaks in.

The launch-parity golden files pin the workspace launcher byte-for-byte
(backend rolling, markers, resume loop) — update them deliberately when changing
launch behavior.

The frontend tests are **not** part of `uv run pytest`. `vitest` is a
`frontend/` devDependency and its config is `frontend/vitest.config.ts`
(`environment: "node"`, separate from `vite.config.ts` on purpose so the
production build is untouched by test settings). CI runs them on every push
(`.github/workflows/ci.yml`: `npm ci` then `npm test` in `frontend/`), next
to the bundle-freshness check:

```bash
cd frontend && npm test           # 803 files, ~14,000 tests (2026-12-29)
```

**Shared and isolated workers.** vitest normally gives every file a fresh
worker and imports its whole module graph again: with 800 files that was
three quarters of the run. `vitest.config.ts` now has two projects over the
same files. `shared` (`isolate: false`) holds the files that leave nothing
behind: they share workers and the modules already imported. `isolated`
holds the files that mock a module (`vi.mock`), stub a global, fake the
clock, spy on a shared object or use a module-level registry (the bars):
each gets a fresh worker, as before. `frontend/vitest.isolation.ts` decides,
from each file's own text, on every run, so a test that starts mocking moves
by itself; `src/__tests__/vitestIsolation.test.ts` checks the rule. A file
that matches no pattern but still leaves state behind goes in its
`ALSO_ISOLATED` with the reason. Both projects use worker threads
(`pool: "threads"`), which start faster than processes. A new test file is
picked up at the next `vitest` start (the lists are read once).

**Cost budgets read CPU time.** A test that holds a cost ("200 routes placed
in well under a second") measures with `src/__tests__/cpuTime.ts`
(`cheapestMs(run, tries)`, or `startClock()` / `elapsedMs()` for one run):
the CPU time of its own thread, the best of a few runs. Per-thread CPU time
needs Node 23.9 or later (`process.threadCpuUsage`); on older Node, CI's 22
included, it falls back to the wall clock, so a budget there leans on the
best-of-N or on a ratio to a smaller run of the same code (see "Tests and
time" below).

**The app's sources come as one module.** `sourceText.ts` gets every
`.ts`/`.tsx`/`.css` under `src/` (but `src/__tests__/`) from the
`appSources` plugin in `vitest.config.ts` (`virtual:mf-app-sources`): the
text is written once per run to one JSON file in the system temp folder
and read from there by each worker. It replaced an eager `import.meta.glob`
that sent ~1,000 modules (13 MB) to each isolated file that read source
text, about half a second per file; now about a sixth of that. A new
source file is picked up at the next `vitest` start.

**No fixed waits in a unit test.** A test that sits out a timeout it is not
about costs every run. Set the module's wait to zero the way its other
tests do (`placement_apply.NO_ANSWER_GAP_S`), stub what the route polls
for (`_row`), and wait for text the fake actually writes. The suite never
reads the person's own Claude transcripts: `tests/conftest.py`'s
`_no_real_transcripts` keeps usage history to roots outside the real home
(one test parsed 1,303 of them on a dev Mac: 15 s, 23 s under load).

### Tests and time

A test that fails on a busy machine while the code is fine teaches people to
rerun it; a bound widened until it cannot fail guards nothing. Three rules,
with helpers in `tests/_timing.py` and `frontend/src/__tests__/cpuTime.ts`:

1. **Wait for a condition, not for a while.** Poll for the thing the next
   line reads (the pane drew its text, the poll is watching, the reader ran)
   with a generous cap (`wait_until(cond, cap=20)`), and assert what came
   back: a fixed `sleep` before a tmux or pty read is a race. The cap only
   matters when the code is broken, so make it large.
2. **"Never waits" is checked without a clock.** Hold the slow part on an
   `Event` the test sets, and assert the call came back while it was still
   held (`returns_within(fn)`, or `not done.is_set()` after the call); hold
   for a minute and allow 10 s, so a wait is plain and a busy runner has room.
   Where the fault is "ran on the event loop", record the thread a fake was
   called on, or have it ask the loop for a callback from its own thread (a
   loop that sits waiting for it never runs one: `test_turn_pause.py`'s
   `_loop_was_held`). Where it is "waited N times", count the calls
   (`test_pty_close_wait.py` records `time.sleep`). A wait a wrong path
   would fall back to (a default timeout, a lane's per-kind wait) is raised
   in the test too, so it cannot hide under the bound.
3. **A cost budget reads CPU time, best of a few runs, or a same-run ratio.**
   `cheapest(fn, tries=3)` (Python, `time.process_time`, which counts worker
   threads too) and `cheapestMs(run, tries)` (frontend). When CPU time is
   not to be had, compare with a baseline measured in the same run: the
   Home page's 1,200 kept entries cost less than twice its 80 drawn ones,
   200 sky routes less than 32 times 50. A yardstick must be the same kind
   of work as what it measures, about as long as one measured piece, and
   timed beside it: a short loop held in the fastest cache moves with the
   runner differently from work over a whole fleet's records (the router's
   scale bar, as a share of such a loop, ran 0.33 to 0.54 on six Linux runs
   while the router itself moved far less). `fleet_work_ms` is the router's
   kind, and `test_router_scale.py` reads the router's own work (its part
   of each preview, on the clock of the thread it runs on, without the web
   framework a busy machine slows more) against the runs either side of
   it. Where the code's own clock decides
   the outcome, give it a virtual one without touching the app: the phone
   speech scenarios run on a `Date.now`/`setTimeout` that jump to the next
   timer, and `mindflock wait` gets a `time` whose `sleep` moves it on.

Each changed test is checked twice: it fails with the fault it guards put
back, and it passes 20 times in a row while `yes > /dev/null` runs on two
cores.

### Source-text page tests

Many page tests assert on the TEXT of a source file through `sourceText.ts`
(`expect(code("components/X.tsx")).toContain(...)`). Some protect a real
rule over every file (no raw colours, every button has a known class, no
`window.confirm`): those are lints and stay. Most only pin how one line is
written, so a harmless rename breaks them while the app works (four broke
that way on 2026-12-29). `python3 scripts/check_source_pins.py` counts each
kind per file (`rule`, `gone`, `css`, `line`, `words`), worst first. For a
new test: render the component or call the function and assert on what it
does (`renderToStaticMarkup` works in the node environment); reach for
`code()` only for a rule that must hold in every file, and then over
`ALL_CODE`, with a message that says the rule.

## Seeing a UI change

`scripts/preview.py` starts a **scratch MindFlock with sample data** from the
current checkout and takes screenshots of it — the way to check a web-UI
change (Overview (formerly the Sky), routes, sidebar, Settings, the phone page) on a live server
instead of hand-mocked API data. It is safe on a working machine: it never
touches the real `~/.mindflock`, the real tmux server, the checkout's
`config.toml`, or ports 9000/8765.

```bash
preview() { uv run --group dev --group web python scripts/preview.py "$@"; }
preview shot --scenario sky --view sky --theme all -o /tmp/sky.png  # boots, seeds, shoots, stops
preview up --scenario routes --detach        # or keep one running: prints its URL
preview shot --view settings/appearance --theme light -o /tmp/s.png  # reuses it
preview shot --view phone -o /tmp/phone.png  # the /m page, 390 px wide
preview down                                 # stop + clean up (also after a crash)
preview scenarios                            # list the scenarios
```

The served UI is the committed bundle (`backend/web/static`): rebuild it
(`npm run build` in `frontend/`) before shooting a frontend change. Read the
PNG back (an agent: with its image-reading tool) — the shot prints the page
errors the browser reported under each file.

**Scenarios** (`--scenario`, seeded through the server's own API):

| Scenario | What it shows |
|---|---|
| `sky` (default) | everything below + to-dos, bell items, a worker's failed report |
| `sessions` | working, idle, a permission question, a crashed agent (offline), uncommitted files, a parent with two workers |
| `routes` | one route per state: running at a Wait stop, waiting for me, paused at a halt point, a failed Command stop (with Retry/Skip), finished, a gone session's route, a session-less route |
| `routes-failed` | just the failed stop and the halt point |
| `unattended` | a scheduled route whose tests failed (Decisions' card with the reason), plus a saved route and a template due in the next minute — one fails, one has no folder — for Schedule's health a minute later |
| `schedule` | what starts by itself (view `schedule`): two scheduled templates (one with the spread on), one not scheduled, and saved routes on a schedule, on a hook and watching main — a card's Edit opens that route's Starts row on Routes › Saved |
| `decisions` / `decisions-empty` | the Decisions deck: a permission prompt, a route waiting for me, one paused at a halt point, a failed stop, Ready to check cards and a working session / nothing waiting, two agents at work (view `decisions`) |
| `decisions-steer` | only the Decisions cards whose session isn't up: a Ready to check card for an offline (crashed) session, a closed one (Recently closed) and a gone (deleted) one — `decisions` has them too, behind the others (view `decisions`) |
| `todo` | a busy To-do (view `#todo`): three permission prompts, a route waiting for me, one paused, a failed stop, five Ready to check cards and eight to-dos of your own, beside every session of `sky` |
| `empty` / `empty-first-run` | no sessions; onboarded / the very first launch |
| `disk-day` | no sessions and no projects, with the sweeps a real day runs turned on (finished workers close themselves after their grace window, the worktree sweep runs): make two projects under the preview home and walk a day of sessions, counting what stays on disk after each step |
| `hub` / `hub-full` / `hub-empty` | Shared files: a screenshot, a log, a snippet, a PDF, a phone screenshot and a picture an agent put, beside three sessions / 30 items / empty (view `hub` opens the drawer) |
| `closed-workers` | Recently closed after a lead's 40 workers finished: 30 of their folders put away, 10 still on disk, the lead, and three more closed sessions — click the clock button to open the list (the workers fold into one line under the lead) |
| `leftovers-empty`, `leftovers-one`, `leftovers-30` | Left over with no folder, one and 30, each a real checkout put away (closed by itself, Remove pressed, session deleted); shoot with `--view '#todo' --click '#todo-leftovers'` |

**1.0 scenarios** (MindFlock 1.0, one per state a ticket's acceptance looks at):

| Scenario | What it shows |
|---|---|
| `v1-fleet` | 13 sessions, one per state of the state table (working, asks: a permission, asks: a choice, ready to review, paused at your stop, waits for you at a stop, failed, agent closed, queued, at its limit, asleep, idle, landed); a lead with two workers; four on routes; one more on `mac-mini`, moved there for memory; the lead switched to the Work account |
| `v1-after-lunch` | `v1-fleet` seen by someone back from lunch: their last input three hours ago (`away.json`), so everything in it came in while they were away and the first page shows While you were away |
| `needs-you-7` | one card of every kind: review, permission, failed stop, paused, a stop to look over, a plan, a scheduled run that failed |
| `plan-card` | two plans waiting for your go: a short one with a heading, a list and code, and one of 120 lines (read from the stub's screen and scrollback: the stub makes no hook call) |
| `routes-running` | seven sessions in the Running list's three groups: a 2-stop and a 5-stop route running and one on the Push lane (Working); a failed Command stop, a stop paused before Push and an Open a PR lane whose agent asks (Needs you); one finished route (Finished today); Ship it, Ticket to merge and Docs review starred in the route picker |
| `first-run-install` / `first-run-no-agent` / `first-run-signed-out` | the first run (not onboarded) while the agent installs underneath / with no agent on the computer / with Claude Code installed but signed out |
| `accounts-pool` | three Claude accounts (Personal, Work, Spare), Personal out: one session waits for its reset, one was switched to Work |
| `memory-tight` | this computer short on memory (a fake reading: 22.4 of 25.4 GB), two sessions asleep for memory, an automatic start held back, and two linked computers (`mac-mini` fine, `work-pc` tight and on battery) |
| `updater-0.24` | a 0.24 settings file: light Heron with the Oriole accent, every sidebar Tools bar on, custom keys, "Goes as far as: commit and push", 0.24's What's new seen — shoot it with `--theme own` |

A fresh scenario home writes no theme, surface or accent, so it opens in the
new-install default, dark Swallow. How the states are made: the stub's
screens (a permission, a choice, a plan, Claude's own 5-hour limit banner, a
crash), routes flown to their stop, a report filed, `sleeping.json`, an
automatic start (`spawned`) held by a live-agent cap of 1 (by the fake
memory reading in `memory-tight`), a `gh` stub that reports a merged PR at
the pushed commit, account folders with plan-usage readings (no token in
them), and small fake MindFlocks on 127.0.0.1 that the sandbox's tailnet
document points at. In `v1-fleet` the asleep session's wake, asked for by a
view that opens its terminal, waits behind that cap, so it stays asleep.
A session you start in the preview with a first prompt shows that prompt
and works on it a few seconds, then settles idle ("nothing was really
changed"), so a walk sees its prompt go in; a session whose role names a
screen plays that screen.

**Views** (`--view`): `sky` (the All tab), `sky/<session>`, `grid`, `decisions`,
`settings`, `settings/<screen>`, `intake`, `schedule`, `new`, `hub`, `phone`, or a
raw `#hash`. For 1.0: `needs-you` (0.24: Decisions), `routes`, `routes/<tab>`,
`routes-canvas[/<session>]` (0.24: the Sky), `settings/<section>` (the 1.0
sections, e.g. `new-work`, `accounts`, `computers`; the 0.24 screens still
work) and `firstrun/agent|project|task` (`#first-run/<step>`, its welcome
kept). `--theme dark|light|all|own` (`own`: the scenario home's own look,
nothing set), `--surface <name>|all` (Settings →
Appearance; several combinations write `name-<theme>-<surface>.png`),
`--width`/`--height`/`--scale`, `--full-page`, `--click 'text=Stops'`
(repeatable: open a menu before the shot). The app's "needs you" pop-up is put
off with Later unless `--keep-popups`.

The sidebar's gauge is off in the sandbox (its memory guard is off). Set
`MFPREVIEW_MEMORY_GUARD=1` to draw the Memory row, read from the real
machine. Set `MINDFLOCK_CPU_PROC_ROOT=<dir>` (a fake `/proc` with
`pressure/cpu` and `loadavg`) to draw the CPU line busy or overloaded on a
calm machine. Both are passed to the scratch server; nothing is written.
`MINDFLOCK_MEMORY_PROC_ROOT=<dir>` (a fake `meminfo`, `pressure/memory` and
`vmstat`, read on every OS) is the memory twin; `memory-tight` sets it.

Shots need Chrome: on `PATH`, `$MINDFLOCK_CHROME`, or macOS's
`/Applications/Google Chrome.app`.

**What it isolates, and how** (`scripts/mfpreview/sandbox.py`):

- a fresh `/tmp/mfpv-*` dir holds `$HOME`, `$MINDFLOCK_HOME`, every
  `MINDFLOCK_*` store, `XDG_*`, `TMPDIR`, the git config and an empty
  `config.toml`; the server gets an **allowlisted** environment (nothing of
  yours leaks: no `CLAUDE_CONFIG_DIR`, tokens, `PORT`, `CS_WEB_MODE`) plus
  `MINDFLOCK_HOME_GUARD=1`, which makes `backend/config/home_guard.py` refuse
  any store path in the real `~/.mindflock` exactly as it does under pytest;
  it refuses to boot if any path in its env leaves the scratch dir;
- its own tmux server: a `tmux` wrapper first on `PATH` unsets `$TMUX` and
  forces `-S <scratch>/tmux/sock` on every call (the server's, hooks', the
  stub's); teardown kills that socket's server only;
- a free port (never 9000/8765), 127.0.0.1 only, auth off, onboarded;
- off: Cursor-window adoption, `claude agents --json`, the systemd slice, the
  ticket pipeline, the update check, voice warm-up, login-shell PATH
  enrichment, MCP attach; `tailscale`, `cloudflared`, `gh`, `systemctl`,
  `security` (the macOS Keychain), editors and Windows interop are failing
  stubs; `PATH` is that stub dir + the system dirs (a scenario without an
  agent drops Homebrew's and `/usr/local`'s, so the machine's own agent CLIs
  stay out of it);
- `claude` is a stub (`scripts/mfpreview/stub_agent.py`) that plays a
  scripted screen per session — working, idle, a permission question, a
  crash — no login, no tokens; it reacts to a key or a typed line, and
  writes each key that reaches a prompt screen to `keys.log` in the scratch
  dir before its screen changes (`Sandbox.keys_heard(title)` reads it);
- one preview at a time per checkout (a lock in `$XDG_RUNTIME_DIR/mindflock-preview-<checkout>`, so worktrees never share one);
  every process it starts carries `MFPREVIEW_ID`, and teardown — on `down`,
  Ctrl-C, SIGTERM, or the next start after a crash — kills the server's
  process group, the scratch tmux server and any tagged straggler, then
  deletes the scratch dir. The server dies with the preview process even on
  SIGKILL (`PR_SET_PDEATHSIG`).

`tests/integration/test_preview_isolation.py` proves it end to end: with a
faked home and listening fake tmux sockets at `$TMUX` and the default path,
a real preview boots and seeds, and afterwards the fake home is byte-for-byte
unchanged, neither socket saw a connection, and nothing of the preview is
left. Not covered: the "idle for 20 min with uncommitted files" chip (it
needs real elapsed time), real agent CLIs other than the stub, peer links and
devices (stubbed off).

## Conventions

- **Go parity is intentional.** PascalCase methods (`Start`, `Pause`,
  `Kill`), error-return executors, and byte-exact JSON all mirror the original
  Go engine. A snake_case (or Go-cased) alias exists only where a caller uses
  it: don't add one speculatively, and drop it with its last caller. Keep new
  engine code consistent with the surrounding style.
- **Providers own CLI-specific behavior.** Don't hardcode launch flags or prompt
  strings in the engine or web server — extend a provider (or add a TOML config).
- **Secrets stay out of git**: `config.toml`, `state.json`, `logs/`,
  `workspaces/` are gitignored.
- **Read paths never write the person's git index.** A session can run in
  place in someone's own checkout, and the server polls it every few seconds.
  Never run `git add -N .` there to make untracked files show up in a diff:
  it turns their new files from `??` into ` A` and stages deleted tracked
  files as `D ` (with a pathspec, `add -N` records removals too). Run the
  diff inside `scratch_index_env(wt)` (`backend/session/git/diff.py`)
  instead: it intent-to-adds into a throwaway copy of the index
  (`GIT_INDEX_FILE`) and gives the same output (`scratch_index_env_or_none`
  when a failed setup should mean "plain diff" rather than an error — the
  Diff tab, Code Map and commit drafting use it). A polled `git status` takes
  `--no-optional-locks`, so it does not refresh their index either.
  `tests/unit/test_intent_to_add.py` checks the index bytes stay identical.
  Two details keep the copy honest: it is made with `shutil.copy2` (the
  index's mtime survives, so git's racy-git check still catches a same-size
  edit made in the same second as the last `git add`), and `add -N` runs
  with `-c core.splitIndex=false` and no `GIT_TEST_SPLIT_INDEX` (a split
  index would otherwise get a new `sharedindex.<sha>` in the REAL gitdir on
  every poll). `tests/unit/test_spawn_review_fixes.py` pins both.

- **A read cache keyed on a file's stat uses `fsutil.stat_sig`.** Two
  writes inside one timestamp tick (1 to 10 ms on Linux, a whole second on
  HFS+) that keep the size leave `(mtime_ns, size)` the same, and an edit
  in place keeps the inode too: a cache keyed on them kept the older
  contents until the next write. `stat_sig(st, path)` adds the inode and,
  while the file is newer than `fsutil.settled` allows, a hash of its bytes
  (no `path`: a value that matches nothing), the way git's racy-git rule
  does. Take it BEFORE the read; take it without `path` just after your own
  write. A memo kept in its own shape (the Code Map's scan records, the
  file view's outlines) stores nothing read from a file that is not
  `settled(st)` yet. A file only ever appended to (transcripts, tool feeds,
  reflogs) grows with every write and keeps `(mtime_ns, size)`.
  `tests/unit/test_stat_settle.py` pins the rule.

- **Everything MindFlock makes has an owner and an end.** A file, folder,
  ref, tmux session or process the code creates goes in the table of
  `backend/web/core/made_by_us.py` (`THINGS`): where it lives, who owns it,
  what ends it, its bound and the code that removes it.
  `tests/unit/test_made_by_us.py` scans the source for every path built under
  the config home, `~/.mindflock-assistant` and the temp dir and fails on one
  the table doesn't name; `tests/integration/test_no_leftovers_run.py` runs a
  session's whole life on a scratch server and fails on anything left that
  the table doesn't name with an end. A temp folder a process makes for
  itself is named with `made_by_us.temp_name(prefix)` (the name carries the
  pid) and removed by that process; what a crash leaves goes at the next
  start of the same kind of process (`made_by_us.sweep_temp`, only our own
  prefixes, only when no live process holds it; a name with no pid waits its
  row's own age: a day, two for a move's, three for a preview's). Run tests
  with `MINDFLOCK_TEMP_SWEEP=0` on a machine whose temp dir isn't yours to
  clean.
- **Every removal and kill goes through one door.** The leftover cleanup
  removes a file, folder, git ref or worktree registration, or ends a
  process, only through `backend/web/core/removals.py` (`remove`, `git`,
  `forget`, `end`), each call with its reason, each written to
  `<home>/logs/removals.log`. `tests/unit/test_removals.py` reads the
  cleanup's modules, server.py's cleanup routes and the helpers they reach
  and fails on a removal in the ordinary spellings anywhere else. A
  worktree registration is forgotten only by the step that removed that
  folder, by name; a repo-wide `git worktree prune` is never run, and a
  registration whose folder is merely missing is never touched.
- **A worktree nobody asked to remove goes only with `may_go`'s pass.**
  `finished_tidy.may_go(path)` answers "may this go, losing nothing?" with
  the one true reason it stays, or a `removals.Pass` (it is `""`); only
  `removals.away(pass, why)` removes it (plain `git worktree remove`, or
  `rmdir` for an empty General folder). The tidy, Disk cleanup's pass and
  its Clear, the re-run and review reclaims and the General sweep all ask
  it; its last step reads the ignored files again. `removals.git` refuses
  `worktree remove` and `removals.remove` refuses a linked worktree unless
  the call says `pressed_by_person=True`, which `test_removals.py` allows
  only in the person's own presses (Put it away, Disk cleanup's Remove of
  one item, the session's Delete, a Reopen undoing its own fresh checkout).

## Known issues

Re-verified against the codebase 2026-10-10; useful when touching these areas:

1. **Old config section names are not aliased.** All code reads `[mindflock]`
   (`ticket_ingestion/config.py` reads `raw.get("mindflock")` and nothing
   else); a local `config.toml` still carrying a section under an earlier
   project name is ignored wholesale, so every key in it — `enabled`, `mode`,
   `open_cursor`, `skip_permissions` — silently reverts to its default (engine
   routing is default-**on**, so a legacy `enabled = false` does not take
   effect).
2. Ingestion is polling-only — there is no webhook listener (the server has no
   webhook route; the orchestrator's "webhook" comments describe a path that
   nothing calls).
3. The clarification handler has no `skip` path —
   `InteractiveClarificationHandler.request_clarification` always returns
   `provide_context`, so the pipeline continues with the original story.
4. Story dedup is id-only — a `skipped` / `failed` ledger entry is never
   retried automatically; the retry is the manual "delete the ledger entry"
   remedy in Incoming work (formerly Intake) (which now shows the stored failure reason beside it).
5. Base clones (`_base_*`) are *not* in the workspace-cleanup preserve list
   (`workspace_cleanup._PRESERVED_NAMES` is empty; only the testmon refresher
   dir and workspaces with a live tmux session are kept); if the pipeline sits
   idle for 3+ days the canonical clone is pruned and re-cloned on next use.
6. Background-job classification (`providers/claude_background.py`) is
   Linux/WSL-only, because it reads `/proc` fd links and `stat`. On a macOS dev
   machine the row's `background` is always null, so the rail's job chip and
   fast-track's background-job hold can't be reproduced there
   ([providers.md](providers.md#background-jobs)).
7. `PREWARM_FIXED` in `backend/web/routes/speech.py` copies literal client
   lines by hand (`static/mobile.js`, `frontend/src/lib/voiceDesktop.ts`,
   `TopBarMic.tsx`, `core/voice_router.py`). Rewording one of those lines
   without updating the tuple silently loses its prewarm cache hit.
8. **PR review never reviews anything after joining a group** (or the log
   says "PR review moved here — n open PRs already handled on <this
   machine's hostname>"): an `automation_here.json` mark written by a
   pre-fix server while Tailscale was still booting named this machine as
   "another device". Fixed — such marks are now ignored with a warning, and
   no mark is written until the roster resolves; deleting
   `automation_here.json` is safe and clears an old one.
9. **Blank white panes in the desktop app** that come back on a small scroll.
   The shell (`electron/main.js`) answers every way-back event — window
   `restore` / `show` / `focus` / `(un)maximize` / `moved` / full screen,
   `screen` display changes, `powerMonitor` resume / unlock, and a `GPU`
   `child-process-gone` (logged to `main.log` as "GPU process gone") — with
   `webContents.invalidate()` plus a `mindflock:repaint` page event that
   redraws every visible terminal ([web-ui.md](web-ui.md#terminals-repaint-when-the-window-comes-back)).
   Shell changes need the Electron app restarted. If panes still go white,
   check `main.log` for GPU restarts; the untried next step is
   `app.commandLine.appendSwitch('disable-features', 'CalculateNativeWinOcclusion')`
   (Windows occlusion tracking), held back until there is evidence for it.
10. **A commit through a hook that runs pytest flipped the repo to
    `core.bare = true`** (seen 2026-11-03, 11-09 and 11-10). The shared
    `.git/config` gained `core.bare = true` (once
    `core.worktree = /tmp/pytest-of-…/test_default_branch_and_fetch_0/upstream`),
    the committing worktree's index held only a tmp repo's `a.txt` (every
    real file staged as deleted), and every git command failed with "must be
    run in a work tree". Cause: `test_flight_triggers` built its git env with
    `dict(os.environ, ...)` at import, before the per-test scrub. Under the
    hook's `GIT_DIR` / `GIT_INDEX_FILE`, its `git -C <tmp> init`
    re-initialised the real repo and its `git add -A` / `commit` rewrote the
    real index. Fixed: the root conftest scrubs those variables at import,
    the helper builds its env per call, and
    `tests/unit/test_git_env_isolation.py` runs the module under hook-style
    variables aimed at a stand-in repo and checks that the stand-in is
    unchanged. To recover a repo hit by this, run
    `git config --file <repo>/.git/config core.bare false`, unset a stray
    `core.worktree` the same way, then `git reset` (mixed) in the affected
    worktree to rebuild its index from `HEAD`. If a stray "a.txt" commit
    landed on the branch, drop it too.
11. **On WSL, an agent can fail to start because the Windows drive is not
    answering** (seen 2026-12-15). Claude Code reads
    `/mnt/c/Program Files/ClaudeCode/managed-settings.json` at every start.
    When `/mnt/c` stalls (heavy Windows load, low memory), the read fails with
    `EIO` and Claude exits 1 with "Unable to read managed policy settings".
    A failure like this used to read as "Agent closed", and a relaunch
    resumed without the first prompt, which left an empty-prompt worker. Now
    the start guard (`backend/web/core/start_guard.py`) keeps the task and
    retries once the file answers. It raises one To-do when retries can't
    fix it ([session-engine.md](session-engine.md#an-agent-that-could-not-start)).
    `mindflock doctor` shows the drive's state (`windows-drive`). A mount
    that has gone bad for good (every path under `/mnt/c` answers `EIO` after
    a long uptime) is remounted by MindFlock itself once `mindflock wsl-drive
    install` has been run on the machine (`windows-drive-repair`;
    [session-engine.md](session-engine.md#an-agent-that-could-not-start)).
    If it still keeps happening, close heavy programs, or run `wsl
    --shutdown` from Windows and reopen MindFlock. To reproduce it without touching the real drive, mount a
    FUSE file system that answers `EIO` over `/mnt/c` inside
    `unshare -rm`, with a scratch `HOME`.

Two other lists are kept next to the code they describe and are not repeated
here — read them before touching those areas:

- [mcp.md → Known gaps](mcp.md#known-gaps): resume after a server restart
  drops the MCP attach and launch args; provisioned launchers bake the attach
  args in; ticket workers and provisioned parents fork from the base branch,
  not HEAD; repository issues aren't startable from the MCP; push failures are
  read off the shell; live sessions get the MCP on their next launch only;
  Claude backgrounds tool calls past ~2 min; waits cap at 1500 s; long-poll
  tracking is per server process; a second `--allowedTools` and Codex
  end-to-end are unverified.
- [ingestion-pipeline.md → Current-behavior caveats](ingestion-pipeline.md#current-behavior-caveats):
  engine routing on by default and only under `[mindflock]`; polling-only;
  the Shortcut archived filter is unconditional and skipped by `fetch(id)`;
  a 404 is not always "deleted" (pending markers are dropped at restart);
  the Incoming work panel's skip reasons use their own state comparison; top-level
  PR comments are fetched by dead code; the clarification "skip" branch is
  unreachable and the standalone story runner passes no
  `--dangerously-skip-permissions`.

## Useful commands

```bash
uv run python scripts/list_workflows.py   # Shortcut workflow/state ids (needs config.toml)
./backend/web/run.sh local            # web UI on localhost:8765
python -m backend.ticket_ingestion      # pipeline (foreground)
tmux ls | grep mindflock_                   # see live agent sessions
```
