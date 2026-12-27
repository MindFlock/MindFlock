# How the desktop app updates itself

This covers the **packaged** app: the installer someone downloads from the
releases page (`MindFlock-Setup.exe`, `MindFlock.dmg`, `MindFlock.AppImage`).
A run from source never updates itself (see `electron/README.md`,
[Updating](../electron/README.md#updating), which also covers the update
mode and the automatic-update rules). To check an update by hand on a real
Windows PC or Mac, follow [desktop-update-test.md](desktop-update-test.md).

## Two parts, one button

A packaged install is two things, and an update moves both:

| Part | What it is | Where it lives | Updated by |
|---|---|---|---|
| **The app** (the shell) | the Electron window | by default `%LOCALAPPDATA%\Programs\MindFlock` (Windows), `/Applications/MindFlock.app` (macOS), wherever the `.AppImage` was saved (Linux) | `electron-updater`, inside the app |
| **The engine** | the `mindflock` CLI and its server, a Python tool venv | `~/.local/share/uv/tools/mindflock` + `~/.local/bin/mindflock` (Linux, macOS, and inside WSL); `%APPDATA%\uv\tools\mindflock` (native Windows) | the installer bundled in the app: `install.sh`, or `install.ps1` on native Windows |

The app installs the engine on first launch, pinned to its own version
(`v<app version>`). Every update button (the toast, Settings → Advanced) and
the automatic run call one function, `updateEverything()` in
`electron/main.js`: **engine first, then the app.**

## How an update happens

1. **Learn of it.** 20 s after launch and every 30 min after, the app asks
   `api.github.com/repos/MindFlock/MindFlock/releases/latest` for `tag_name`
   and compares it with its own version (`cmpVersion` in `electron/update.js`:
   dotted numbers, `v` and any `-beta`/`+build` suffix ignored). The engine's
   version comes from the local server (`GET /api/remote/hello`) and is
   compared with the same tag. Offline or any non-200 is silent; it tries
   again next time. Update mode **Off** skips all of this.
2. **Download the app** — in the background, as soon as it is seen.
   `electron-updater` reads the release's `latest.yml` (Windows),
   `latest-mac.yml` (macOS) or `latest-linux.yml` (Linux), then downloads
   `MindFlock-Setup.exe`, `MindFlock.zip` (macOS, universal) or
   `MindFlock.AppImage`, using the `.blockmap` files to fetch only what
   changed when it can. Nothing on disk changes yet.
3. **Verify the app.** The download's SHA-512 must match the one in
   `latest*.yml`, or it is thrown away (`sha512 checksum mismatch`). On macOS,
   Squirrel.Mac also refuses a build not signed by the same (self-signed)
   identity as the running app — but only at install time, after the click
   (the app never installs on quit, so Squirrel isn't handed the update
   before then). Windows builds are not code-signed, so there is no
   Authenticode check — the SHA-512 is all there is.
4. **Update the engine** (when it is behind the target and is a release
   install). The app runs its bundled installer with
   `MINDFLOCK_INSTALL_REF=v<target>`. The installer resolves the tag to a
   commit with `git ls-remote` and has uv build exactly that commit from
   GitHub — it reads no release asset. It first **builds the new engine
   beside the old one** (a scratch tool dir), so a network drop or a broken
   build changes nothing; only then does it move the old venv aside, install
   for real from the warm cache, and put the old one back if that fails.
   (`install.sh` since this release; `install.ps1` always has.) The running
   server keeps serving meanwhile.
5. **Apply.** With an app update: stop the server if the engine changed,
   then `quitAndInstall` — Windows runs the NSIS installer silently and
   restarts the app, macOS swaps the bundle and relaunches, Linux replaces
   the `.AppImage` file in place and starts it. The new app starts the new
   engine's server. Engine only: stop the server, wait for the port to free
   up, start the new one, and wait (90 s) for it to answer with the new
   version.
6. **Tell the person.** The next page shows *Updated to MindFlock X.* once.

Release assets the updater reads: the GitHub API's `releases/latest`,
`latest.yml`, `latest-mac.yml`, `latest-linux.yml`, `MindFlock-Setup.exe` (+
`.blockmap`), `MindFlock.zip` (+ `.blockmap`), `MindFlock.AppImage`. The
`.dmg`, the `*.sha256` files, the wheel, the sdist and `SHA256SUMS` are for
people and download buttons. **Never rename an asset**: the README buttons
use `/releases/latest/download/<name>` and the `latest*.yml` files name them.

## Running sessions

Agent sessions live in tmux (or the Windows session host), not in the server
or the app, so they keep running through both an engine restart and an app
swap; the window reconnects to them. Turns that are mid-way survive, but
their live events pause while the server restarts, which is why the
automatic run waits until nobody is working (rules in
`electron/README.md`, [Automatic updates](../electron/README.md#automatic-updates)).

## When something goes wrong

| What happens | What the person sees | What is left |
|---|---|---|
| Offline / GitHub unreachable | nothing (tries again in 30 min) | everything as it was |
| App download cut off, or its checksum is wrong | the toast offers **Update**; a click retries the download once, then opens the release page | the installed app untouched |
| A release whose `latest*.yml` isn't uploaded yet (the first minutes after a tag) | same as above | untouched; the next check finds it |
| Engine install fails (network, a bad build, an unknown tag) | *The engine update failed (exit N). Your engine was left as it was…* — **Retry** | the old engine, still running |
| App swap fails (the updater reports an error, or the app is still running 30 s later — 3 min on macOS, where Squirrel checks the signature only now) | *MindFlock X downloaded but couldn't install itself…* — **Retry**, or the download page; the server is started again if it was stopped | the old app, the new engine |
| The new engine doesn't answer within 90 s (engine-only update) | *The engine was installed, but the server didn't come back…* | the new engine; the offline page shows its log and **Try again** |
| The engine no longer runs at all (native Windows only detects this) | the **Repair the engine** page | a one-click reinstall |
| The app is behind the engine | *Your engine is newer than the app — update the app* | the engine is never downgraded |

There is **no automatic rollback of a new engine that installs fine but
crashes on start**: the person gets the server's log, **Try again**, and the
manual line on the offline page. A failed *install* never gets that far — the
old engine stays.

## The tray, keeping awake, and the badge

The app has a presence outside its window as well. Everything below comes from
`GET /api/instances`, the same list the web UI polls. The server answers it
from its tick snapshot, so one more reader costs nothing. The shell reads it
every 5 s while the server answers and every 15 s while it doesn't. The
first read comes 3 s after the window opens, so startup never waits on it. A
server that is down or restarting only turns the icon plain. Code:
`electron/tray.js` (the Electron half) and `electron/presence.js` (the pure
rules, tested in `electron/test/presence.test.js`).

- **Tray / menu-bar icon.** The app tile (on macOS, the flock as a template
  image the menu bar recolours) when nothing needs you; a gold dot in its
  corner when a session does. The tooltip reads "MindFlock — 2 sessions need
  you". The number is the server's one Needs you count
  (`GET /api/decisions`), the same as the badge, the page and the phone; an
  older server without it gives the sessions asking. The menu names the
  sessions asking and opens the app for the rest ("and 3 more…"). "Needs you" is the web UI's bell (`deriveSessionState`'s
  `inBell` states, in the same words: Question, Offline, Pre-commit failed,
  Checks failing, Confirm verified, a route waiting on you, …). It includes
  sessions on your other devices, as the bell does. A session counts once
  two reads in a row agree, so a single read never blinks the dot. It goes
  away on the first read after you answer.
  The menu lists those sessions (up to eight); picking one brings its
  pop-out forward, or the main window opened on that session, the same
  path a notification click takes (`notify:click`, `session:<title>`).
  Below them are the keep-awake choice, **Open MindFlock** and **Quit
  MindFlock**. On Windows a left click on the icon opens the window. Closing
  the window still quits the app, as before.
- **Keep this computer awake** (the same words as Settings › General).
  While at least one session on *this*
  machine is `working`, the app holds Electron's `powerSaveBlocker` in
  `prevent-app-suspension` mode. The computer doesn't sleep, but the
  display still can. It lets go 45 s after the last working turn, so the
  gap between two turns doesn't drop it. The choice, in the tray menu:
  **While agents work, plugged in** (the default on Windows and macOS, which
  report AC vs battery; the hold drops as soon as you unplug), **While agents
  work, on battery too**, or **Off**. Linux can't tell the power source, so
  there the default is **Off** and the choice is **While agents work** or
  **Off**. Its status line says it as Settings does ("Keeping this computer
  awake…", "Nothing working — sleep is allowed"). It is
  saved in `keep-awake.json` in the app's user-data folder (the dev shell
  has its own). A Settings switch in the page can use
  `window.mfawake.get()` / `.set(mode)` (preload.js).
- **Badge.** The same count on the dock icon (macOS, `app.setBadgeCount`;
  macOS shows it only when MindFlock may send notifications), on the launcher
  icon (Linux desktops that support the LauncherEntry API), or as an overlay
  on the taskbar button (Windows: a gold disc with 1–9, or 9+).

The icons are drawn from `electron/build/icon.png` by
`node electron/tray/make-icons.js`, which writes the PNGs in
`electron/tray/`. Run it again when the logo changes. A test fails while a
committed icon differs from what the script draws.

**Checking it by hand** (Windows; the same steps work on macOS):

1. Open the app and find the MindFlock tile in the notification area (it may
   be under the ^ overflow). Its tooltip reads "MindFlock" ("MindFlock
   (dev)" for the dev window). Right-click it:
   "Nothing needs you", the keep-awake submenu with **While plugged in**
   ticked, Open, Quit.
2. Plugged in, start a session on a long task. Within 10 s, run
   `powercfg /requests` in an admin PowerShell: `MindFlock.exe`
   (`electron.exe` for the dev window) is listed under SYSTEM. The tray
   menu says "Keeping this computer awake — 1 session working". About a minute after the turn ends, `powercfg /requests` no
   longer lists it.
3. Unplug: the hold goes within a second and the menu says "On battery —
   sleep is allowed". Pick **Always, on battery too**: it holds again. Pick
   **Never**: it lets go. The choice survives a restart of the app.
4. Make a session ask something (a permission dialog). Within about 10 s the
   tile shows the gold dot, the tooltip says "1 session needs you", and the
   taskbar button wears a gold "1". Pick the session in the tray menu: the
   window comes forward on that session. Answer it: the dot and the overlay
   go on the next read.
5. Quit from the tray: the app closes and the tray icon goes with it.

## Testing

- `node --test` in `electron/` — the pure rules (`update.test.js`,
  `autoupdate.test.js`, `update_mode.test.js`, `update_hardening.test.js`).
- `electron/test/update_sim.test.js` (Linux, after `npm ci` in `electron/`;
  `ELECTRON_SKIP_BINARY_DOWNLOAD=1` is enough) — the real `electron-updater`
  against a local feed: a verified download replaces a fake installed
  AppImage and relaunches it; a wrong checksum, a cut-off download, a
  missing `latest-linux.yml` and no network leave it untouched; each OS
  picks its own `latest*.yml` and installer.
- `tests/integration/test_engine_update_sim.py` — the real `install.sh` in a
  sandbox `$HOME` against a local git repo and a local package index: an
  update lands; a cut-off download, an unresolvable release, an unknown tag
  and a failed final install all leave the old engine working.
- `electron/test/presence.test.js` — the tray, keep-awake and badge rules,
  and `tray.js` driven with fake Electron objects and a fake clock. A real
  tray, a real sleep hold and a real badge are checked by hand ("Checking
  it by hand" above).
- Not covered by any automated test: the Windows NSIS swap and the macOS
  Squirrel swap themselves. [desktop-update-test.md](desktop-update-test.md)
  is the manual check.
