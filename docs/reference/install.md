# Download, install, update and uninstall

> Moved here from the top-level README (2026-12-09) when the README became a
> short feature wall. The text is the README's own; only links were adjusted.
> Start at the [README](../../README.md) or [docs/reference/](index.md).

## Download

<div align="center">

[![Download for Windows](https://img.shields.io/badge/Download-Windows-0078D6?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock-Setup.exe)
[![Download for macOS](https://img.shields.io/badge/Download-macOS-000000?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.dmg)
[![Download for Linux](https://img.shields.io/badge/Download-Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black)](https://github.com/MindFlock/MindFlock/releases/latest/download/MindFlock.AppImage)

<sub>Each button downloads the newest release · [all versions, checksums, and the Python wheel](https://github.com/MindFlock/MindFlock/releases)</sub>

</div>

| | What you get | Anything else? |
|---|---|---|
| **Windows** | `MindFlock-Setup.exe` — the app. Its engine runs natively on Windows 10 1809+ / 11 (no WSL) and is installed on first launch. | Nothing — first launch installs the engine, Git for Windows (with winget, if missing) and your agent. Already run MindFlock inside WSL2? The app keeps using that engine ([below](#windows)). |
| **macOS** | `MindFlock.dmg` (universal — Apple silicon & Intel). Drag to Applications. | **Gatekeeper will block the first open** (the build is self-signed, not notarized): System Settings → Privacy & Security → **Open Anyway**, or `xattr -dr com.apple.quarantine /Applications/MindFlock.app` — [details below](#download). Then first launch offers **Set up MindFlock on this computer** — one click, no terminal. If Apple's Command Line Tools (git) are missing, the app opens Apple's installer and waits for it; Homebrew is installed along the way if missing (your password, once). |
| **Linux** | `MindFlock.AppImage`. `chmod +x` it and run. | Same — first launch sets everything up for you. |

First launch is one flow: the engine installs under your home folder (no admin
rights), then the app opens on **Setup → Dependencies** with one **Install**
button for tmux and your coding agent (it may ask for your password once), then
**Sign in to Claude** (or your agent) in the same window. The app auto-starts
the engine every time after that. If the engine is missing, the app's waiting
page says so and shows the exact command.

<details>
<summary><b>Windows: native, or your existing WSL2 setup</b></summary>

The engine runs **natively** on Windows 10 1809 or newer: sessions live in
MindFlock's own session host (ConPTY — no tmux, no WSL), and their launch
scripts run in Git for Windows' `bash.exe`, which the setup installs with
`winget` when it's missing. Nothing to prepare first.

**Already run MindFlock inside WSL2?** That keeps working exactly as before:
the app goes on using the WSL engine as long as no native one is installed.
`MINDFLOCK_DESKTOP_ENGINE=wsl` (or `native`) picks one explicitly
([electron/README.md](../../electron/README.md)).

</details>

<details>
<summary>These builds aren't from a paid developer account — what you'll see on first launch</summary>

MindFlock has no Apple Developer ID or Windows Authenticode certificate (both
are paid, per-year subscriptions). The macOS build *is* signed, but with a
free self-signed certificate — enough to keep macOS from re-asking for folder
permission on every launch, not enough to satisfy Gatekeeper. So on first
launch:

**macOS — "Apple could not verify MindFlock is free of malware."**

That dialog has no **Open** button, and the old Control-click → **Open**
shortcut was removed in macOS Sequoia. To open it anyway (you only do this
once):

1. Drag **MindFlock** into your **Applications** folder and try to open it. The
   warning appears — click **Done** to dismiss it.
2. Open the  menu → **System Settings…** → **Privacy & Security**.
3. Scroll down to the **Security** section. You'll see a line like
   *"MindFlock was blocked to protect your Mac."* with an **Open Anyway**
   button next to it. Click it.
4. Confirm with **Open Anyway** again and authenticate with Touch ID or your
   password. MindFlock launches, and macOS remembers the choice — you won't be
   asked again.

Prefer the terminal? This does the same thing in one line:

```sh
xattr -dr com.apple.quarantine /Applications/MindFlock.app
```

The **first time** MindFlock reads a folder under Documents, Desktop,
Downloads, or an external drive, macOS asks *"MindFlock would like to access
files…"* — click **Allow**. Because the app is signed, that grant sticks; it
won't ask again for that folder.

- **Windows** — SmartScreen's "Windows protected your PC". Click **More
  info** → **Run anyway**.
- **Linux** — no prompt; AppImages aren't signed by convention.

Every release ships a `.sha256` beside each installer (and `SHA256SUMS` for
the Python artifacts), and the builds are produced in public by
[the Release workflow](../../.github/workflows/release.yml) straight from the tag —
so you can check both the bytes and what produced them.

</details>

## Installation

Most people want the [download buttons above](#download). This section is the
same thing spelled out, plus every other way in.

Two pieces: the **server/CLI** (runs the engine) and the **desktop app**
(the one client, Electron — [electron/README.md](../../electron/README.md)). The
desktop app installs the server itself on first launch; without it, it's two
commands.

### 1. Server + CLI

On Linux, macOS, or inside WSL on Windows (the desktop app runs this for you
on first launch):

```bash
curl -LsSf https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.sh | sh
```

#### Windows

On native Windows, in PowerShell (5.1 is enough; no admin rights) — the
desktop app runs the same script on first launch:

```powershell
irm https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.ps1 | iex
```

It is `install.sh`'s twin: it checks for Windows 10 1809+ (ConPTY), installs
**Git for Windows** with `winget` if it's missing (its `bash.exe` runs every
session's launch script), brings uv (Astral's pinned, sha256-verified
installer), installs the newest release of `mindflock` into `~\.local\bin`
and ends on the same three steps. `mindflock doctor` then checks Git for
Windows, the **session host** (ConPTY and its packages — native Windows has no
tmux row), Python and your agent CLI; `mindflock doctor --fix` installs what's
missing with `winget` and the agents' own Windows installers (Claude Code's is
`irm https://claude.ai/install.ps1 | iex`). Options: `-Join 'COMPUTER CODE'`,
and the same `MINDFLOCK_INSTALL_*` variables as `install.sh`. **WSL is still
supported**: run `install.sh` inside your distro instead, as before.

No repo clone, no Python setup needed — the installer brings
[uv](https://docs.astral.sh/uv/) (no root), installs the newest **release**
of the `mindflock` command (`MINDFLOCK_INSTALL_REF=main` installs unreleased
code instead), and finishes with the three steps to your first agent — install
the tools, sign in to your agent, pick a project folder, each ✓ or ✗ — and one
next command: `mindflock init`, which installs anything still missing (git,
tmux, `claude`) in one go, signs your agent in and picks the folder.

**A second computer?** On the first one, Settings → Your computers → **Add a
computer** → *New computer with nothing installed yet?* (or `mindflock devices
bootstrap`) gives one line to paste on the new one. It installs the same
MindFlock version, signs in to Tailscale, and joins your computers, so your
settings, GitHub token and ticket sources come along:

```bash
curl -LsSf https://raw.githubusercontent.com/MindFlock/MindFlock/v<version>/install.sh \
  | MINDFLOCK_INSTALL_REF=v<version> sh -s -- --join '<computer> <CODE>'
```

Then open the app's **Setup** (or run `mindflock init`): one ordered list —
the tools, "first computer or join one?" (`mindflock init` asks it only when
another MindFlock answers on your tailnet; `mindflock join` works any time),
your agent's sign-in, Tailscale when you have more than one computer,
**Connect GitHub** (a browser sign-in, no token to copy when gh is installed),
and your project folder.

> **Note on `curl | sh`:** it isn't a blind one — the uv installer it fetches
> is version-pinned and sha256-verified before it runs, and the requested
> branch/tag is resolved to a full commit SHA that is printed and pinned for
> the install, an audit trail for what actually ran. Threat model and
> disclosure contact: [SECURITY.md](../../SECURITY.md).

**Updating** is `mindflock update`, re-running the `install.sh` line above
(a supported way to update a CLI-only install: it installs the newest release
in place, same as the desktop app pins, and restarts a server already
running), or the **Update** button in Settings → Advanced: the server reinstalls itself and restarts onto
the new version on its own, and if the new version doesn't come back up the
previous one is put back. **Settings → Your computers → Update all my computers** (or
`mindflock devices update`) updates every one of your computers, one at a
time. Your sessions are tmux sessions, so nothing running is lost. A
contributor's editable install is refused rather than replaced.

<details>
<summary>Prefer your own tooling? (uv / pipx / from source)</summary>

```bash
# uv — pin the newest release tag (what install.sh and the desktop app
# install); replace v<version> with the tag on the Releases page
uv tool install "mindflock[web] @ git+https://github.com/MindFlock/MindFlock@v<version>"

# pipx — same tag
pipx install "mindflock[web] @ git+https://github.com/MindFlock/MindFlock@v<version>"

# from a clone (contributors)
git clone https://github.com/MindFlock/MindFlock
cd MindFlock
uv sync --group web
```

</details>

### 2. Desktop app

Use the [download buttons](#download), grab any past build from
[Releases](https://github.com/MindFlock/MindFlock/releases), or build it
yourself:

```bash
cd electron && npm install && npm run dist
```

It finds — and auto-starts — the server by itself.

### Requirements

| Requirement | Notes |
|---|---|
| **OS** | Linux, macOS (Apple silicon & Intel), Windows 10 1809+ / 11 natively, or Windows via WSL2 |
| `tmux` ≥ 2.4 | On `PATH`; checked, with its version, by `mindflock doctor`. Required — every session runs in a detached tmux session, unless you choose [herdr](../herdr.md) (0.9.5 or newer) instead. **Not on native Windows**: sessions run in MindFlock's session host (ConPTY) instead |
| Git for Windows | **Native Windows only, required**: its `bash.exe` runs every session's launch script. `mindflock doctor --fix` installs it with `winget` |
| `git` ≥ 2.17 | Checked by the doctor but reported as **optional** (`info`): sessions can run in plain folders without it, but isolated worktrees, Diff, commit and PR all need it, so the doctor keeps it in the install plan |
| A coding-agent CLI | `claude` (Claude Code) by default |
| A git remote you can already push to | **SSH or HTTPS — either works.** MindFlock pushes with plain `git push` over the remote your repo already has, verbatim, and never rewrites it. If `git push` works in your terminal, it works here |
| Optional — `gh` (GitHub CLI) | Only makes **Open PR** / **Merge** one click. Without it they fall back to a GitHub token (Incoming work → Pull requests), and without a token to a prefilled compare URL you open in your browser. Never involved in pushing. The PR-review poller runs on the same token and treats `gh auth token` as just one place to find it |
| Optional — everything else | `cursor` (IDE integration), `tailscale` (multiple computers + phone) |

### Uninstalling

`uv tool uninstall mindflock` removes the venv and the `mindflock` shim, but
not the worktrees MindFlock registered *inside your repositories*, nor the
activity hooks it merged into their `.claude`/`.codex` settings — which keep
firing (and keep re-creating `~/.mindflock-assistant`) after the engine is
gone. Undo those first:

```bash
mindflock uninstall --dry-run   # see exactly what would be removed
mindflock uninstall             # worktrees, hooks, scratch files (keeps settings + history)
mindflock uninstall --purge     # …and delete ~/.mindflock + ~/.mindflock-assistant
uv tool uninstall mindflock     # finally, the engine itself
```

On macOS the desktop app additionally leaves `/Applications/MindFlock.app`,
`~/Library/Application Support/MindFlock`, `~/Library/Logs/MindFlock` and
`~/Library/Preferences/ai.mindflock.desktop.plist`. Full details in
[docs/cli.md](../cli.md#mindflock-uninstall---purge---keep-worktrees---dry-run---yes).

## Development

```bash
git clone https://github.com/MindFlock/MindFlock
cd MindFlock
uv sync --group web --group dev   # web = FastAPI server deps, dev = pytest
uv run mindflock doctor           # checks git, tmux, your agent and its sign-in (+ gh)
uv run mindflock serve            # localhost:8765, from a repo you want to manage
```

Run the test suite (unit + property-based [hypothesis] + integration):

```bash
uv run pytest
```

See [docs/development.md](../development.md) for the full test map and
project layout.
