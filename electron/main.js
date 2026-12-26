'use strict'
// MindFlock desktop shell (Electron) — THE MindFlock client, all platforms.
//
// A single frameless BrowserWindow loads the MindFlock UI from the local
// server over localhost, auto-starting that server when nothing answers:
//   * Windows — the engine runs natively (`mindflock serve`, sessions in the
//     MindFlock session host, docs/windows.md), spawned hidden; or, for
//     someone who already runs it there, inside WSL2 via wsl.exe
//     (electron/engine.js decides which; MINDFLOCK_DESKTOP_ENGINE=native|wsl).
//   * Linux / macOS — the server runs natively; it's spawned directly.
// We inject a slim title strip + thin scrollbars. Electron gives frameless
// windows native drag (-webkit-app-region) and native edge-resize, so none of
// that is hand-rolled (which is what fought us under WSLg/Wayland).

const { app, BrowserWindow, ipcMain, shell, Menu, dialog, Notification, clipboard, powerMonitor, Tray, nativeImage, powerSaveBlocker } = require('electron')
const path = require('path')
const net = require('net')
const http = require('http')
const https = require('https')
const fs = require('fs')
const os = require('os')
const { spawn, spawnSync } = require('child_process')
const logger = require('./logger')
// Pure first-launch helpers (log tail, start-state selection, Homebrew / CLT
// detection, the first-launch marker) — shared with electron/test.
const fl = require('./firstlaunch')
const upd = require('./update')
// Which engine Windows drives (native or WSL) and how a native one runs.
const eng = require('./engine')
// Pop-out windows: placement, the saved list and the registry (pure).
const pop = require('./popouts')
// Launch flags, the per-profile dev identity and the server guard (pure).
const lnch = require('./launch')
// A window's page answered with an HTTP error: which loads count, the page's
// text, the background probe's verdict (pure).
const le = require('./loaderror')
// The tray / menu-bar icon, keep-awake and the dock / taskbar badge (tray.js:
// the Electron half; presence.js: the pure decisions).
const presenceTray = require('./tray')

// Windows attributes toast notifications by AppUserModelID. Without setting it,
// toasts are labeled "electron.app.MindFlock" with no icon. The packaged app
// must use the installer's appId (the NSIS Start-menu shortcut carries that
// AUMID, which is where Windows gets the display name + icon); dev runs fall
// back to the exe path so toasts still appear at all.
if (process.platform === 'win32') {
  app.setAppUserModelId(app.isPackaged ? 'ai.mindflock.desktop' : process.execPath)
}

// Launch flags for what the dev launchers used to set as environment
// variables: a Windows shortcut can pass arguments but not environment, and
// a .bat launcher (the only way to set it) opens a console window every
// time. `--mindflock-url=…`, `--mindflock-engine=native|wsl`,
// `--mindflock-profile=…` and `--mindflock-repo=…` set MINDFLOCK_URL,
// MINDFLOCK_DESKTOP_ENGINE, MINDFLOCK_DEV_PROFILE and MINDFLOCK_REPO before
// anything below reads them (electron/launch.js LAUNCH_FLAGS). The flag wins
// over an inherited variable: it is what this shortcut asked for, while the
// environment may be another launcher's (Windows programs started from WSL
// inherit the WSL dev launcher's MINDFLOCK_URL=…:9000).
lnch.applyLaunchFlags(process.argv, process.env)

// Dev sandbox — the dev launcher (run-dev.bat) sets MINDFLOCK_DEV=1 so this
// shell runs FULLY ISOLATED from the installed prod app: its own userData
// (config, logs, window state, per-origin localStorage under a separate
// "MindFlock (dev)" dir) and a distinct taskbar identity + icon. The server —
// and therefore sessions — stays shared (same MINDFLOCK_URL). Entirely inert
// when the env var is unset, so packaged prod builds are unaffected.
const DEV = process.env.MINDFLOCK_DEV === '1' || process.argv.includes('--mindflock-dev')
const DEV_ICON = DEV
  ? (process.env.MINDFLOCK_DEV_ICON ||
     path.join(__dirname, process.platform === 'win32' ? 'dev-icon.ico' : 'dev-icon.png'))
  : null
// MINDFLOCK_DEV_PROFILE names the dev profile, so two dev shells (the WSL one
// and the native-Windows one) can run side by side: one profile is one
// single-instance lock, one userData dir — and one taskbar identity.
const DEV_PROFILE = lnch.devProfile(process.env)
// The dev shell's own taskbar/toast identity, ONE PER PROFILE. Kept STABLE: it
// is what a pinned taskbar button and any already-registered shortcut are
// keyed on, so renaming it silently orphans both. The default profile keeps
// the pre-profile id (ai.mindflock.desktop.dev); another gets a suffix from
// its name ("MindFlock (native)" -> ai.mindflock.desktop.dev.native). Sharing
// one id made the pin open whichever dev shell had run LAST.
const DEV_AUMID = 'ai.mindflock.desktop.dev' + lnch.devAumidSuffix(DEV_PROFILE)
// What Windows should PRINT above a dev notification, and the Start-menu
// shortcut's name: prod's product name with the suffix this build already
// wears everywhere else ("MindFlock-dev"; "MindFlock-dev (native)" for another
// profile). See ensureDevToastName().
const DEV_TOAST_NAME = 'MindFlock-dev' + lnch.devNameSuffix(DEV_PROFILE)
// A run from SOURCE: the dev shell, or any unpackaged `electron .` run (what
// the dev launcher starts on Windows: electron.exe "\\wsl.localhost\…\electron"
// --mindflock-dev). Such a shell is a git checkout, not a release build: it
// can't swap itself (electron-updater needs an installed app), and a release
// download would replace the checkout rather than update it. So it never
// offers, announces or auto-installs an app update, and never offers the
// engine one either (the engine beside it is the developer's own) — Settings
// → Advanced says "running from source — update with git" instead. Checks
// are logged as skipped, not silently absent.
const SOURCE_RUN = DEV || !app.isPackaged
if (DEV) {
  app.setAppUserModelId(DEV_AUMID) // own taskbar group + icon, per profile
  try {
    app.setPath('userData', path.join(app.getPath('appData'), DEV_PROFILE))
  } catch (e) { /* fall back to the shared dir if this platform disallows it */ }
}

// Give the dev AUMID a NAME, or Windows prints the id itself.
//
// A toast is headed by the display name of the Start-menu shortcut registered
// for the AUMID that raised it — that is the whole reason the packaged app sets
// the installer's appId (the NSIS shortcut carries it). Dev sets an AUMID of its
// own for a separate taskbar group, but nothing had ever written a shortcut for
// it, so Windows fell back to printing the raw string and every dev notification
// was headed "ai.mindflock.desktop.dev" instead of a name.
//
// So write that shortcut ourselves, once, into the per-user Start menu. It
// targets electron.exe DIRECTLY with the app dir + the dev flag (the same shape
// the README's pin-to-taskbar recipe uses — a .bat would make Windows attribute
// the icon to cmd.exe), which also makes it a working launcher rather than a
// decoy that exists only to be read. A working launcher of THIS run: its
// arguments carry every launch flag this run has (--mindflock-url/-engine/
// -profile/-repo, from flags or inherited env — run-dev.bat's variables), and
// each profile has its own shortcut and AUMID, so the pin of one dev shell
// never opens the other.
//
// Windows-only, and only in dev: prod already has the installer's shortcut, and
// no other platform resolves notification identity this way.
// A shortcut's icon has to live where the Windows SHELL can read it.
//
// `IconLocation` is not loaded by us — we hand Windows a path and the shell
// extracts the icon from it later, in whatever process is drawing a Start-menu
// tile, a taskbar button, or the app logo on a toast. On the supported Windows
// shape that path was the checkout itself, which is a WSL share
// (`\\wsl.localhost\<Distro>\...`), and the shell's icon extraction does not
// resolve it: the toast came up headed correctly and badged with the generic
// white document icon. Nothing was wrong with the .ico — the window and taskbar
// icons load the very same file and always looked right, because Electron reads
// those itself with an ordinary file read.
//
// So for a UNC source, keep a copy on the local disk — in the dev profile dir,
// which is per-user, always local, and thrown away with the rest of the dev
// state — and point the shortcut at that. Byte-compared rather than blindly
// rewritten, so a changed MINDFLOCK_DEV_ICON is picked up and an unchanged one
// costs a 77KB read. Returns null if it cannot be staged, and the caller falls
// back to the exe's own icon rather than writing a path that renders as blank.
//
// A local checkout keeps using its own file: the copy is a workaround for the
// share, not an improvement. (A mapped network drive would need it too and does
// not get it — no one runs the supported shape that way.)
function stageShortcutIcon (src) {
  try {
    if (!src || !fs.existsSync(src)) return null
    if (!src.startsWith('\\\\')) return src // already local — nothing to fix
    const dst = path.join(app.getPath('userData'), 'dev-icon.ico')
    const from = fs.readFileSync(src)
    let have = null
    try { have = fs.readFileSync(dst) } catch (e) { /* first run */ }
    if (!have || !have.equals(from)) {
      fs.mkdirSync(path.dirname(dst), { recursive: true })
      fs.writeFileSync(dst, from)
    }
    return dst
  } catch (e) {
    console.warn('[mindflock] could not stage the dev shortcut icon:', e && e.message)
    return null
  }
}

function ensureDevToastName () {
  if (!DEV || process.platform !== 'win32') return
  try {
    const programs = path.join(
      app.getPath('appData'), 'Microsoft', 'Windows', 'Start Menu', 'Programs'
    )
    const link = path.join(programs, DEV_TOAST_NAME + '.lnk')
    // A shortcut's icon must be an .ico; MINDFLOCK_DEV_ICON may legitimately be
    // a .png (that override is shared with the window/dock icon, which takes
    // either), so fall back to the exe rather than writing a broken IconLocation.
    const ico = DEV_ICON && DEV_ICON.toLowerCase().endsWith('.ico') ? DEV_ICON : null
    const icon = (ico && stageShortcutIcon(ico)) || process.execPath
    const want = {
      target: process.execPath,
      args: lnch.devShortcutArgs(app.getAppPath(), '--mindflock-dev', process.env),
      cwd: path.dirname(process.execPath),
      icon,
      iconIndex: 0,
      appUserModelId: DEV_AUMID,
      description: 'MindFlock dev shell (' + DEV_PROFILE + ': isolated profile, shared server)'
    }
    // Rewrite only when it is missing or has drifted — an electron.exe that
    // moved, an icon override that changed. Touching the .lnk on every launch
    // would churn the Start menu's index for nothing.
    let have = null
    try { have = shell.readShortcutLink(link) } catch (e) { /* not there yet */ }
    if (have &&
        have.target === want.target &&
        have.args === want.args &&
        have.icon === want.icon &&
        have.appUserModelId === want.appUserModelId) return
    fs.mkdirSync(programs, { recursive: true })
    shell.writeShortcutLink(link, 'create', want)
    console.log('[mindflock] dev toast identity registered:', link)
  } catch (e) {
    // Cosmetic, and the Start menu can be locked down by policy: a dev run must
    // still start (with the old raw-id heading) rather than fail over a label.
    console.warn('[mindflock] could not register the dev toast name:', e && e.message)
  }
}

// Log the auto-started server appends to (stdout+stderr), so a startup crash
// BEFORE the Python log module initialises is still captured. Lives in the
// server-side home (inside WSL on Windows; the user's home on Linux/macOS);
// surfaced in the offline page / README for support.
const WSL_SERVER_LOG = process.env.MINDFLOCK_WSL_LOG || '~/.mindflock/desktop-server.log'

const APP_URL = process.env.MINDFLOCK_URL || 'http://localhost:8765'
// The only origin the window may navigate to (the local server). Everything
// else opens in the system browser — see the will-navigate guard below.
const APP_ORIGIN = (() => { try { return new URL(APP_URL).origin } catch (e) { return null } })()
const RETRY_MS = 2500
// After we kick off a server spawn, suppress further spawns for this long so the
// 2.5s retry loop (which now re-ensures the server on every failed load) does not
// launch a second python while the first is still booting -- they would fight
// over port 8765. Comfortably longer than a cold boot (venv + imports).
const SPAWN_COOLDOWN_MS = 15000
let lastSpawnAt = 0

// What we know about the server process we spawned, for the offline page: when
// it started, whether the port has answered since, and whether it exited first
// (a crash on boot). Only observable on Linux/macOS, where the bootstrap shell
// is our own child and execs into the server; on Windows the hidden wscript
// transport gives us no process to watch, so `exited` stays null there.
let serverStart = { startedAt: 0, answered: false, exited: null }

// The spawned server's log, as a path THIS machine can read ('' on Windows,
// where it lives inside the WSL distro).
function serverLogPath() {
  if (WIN_WSL) return ''
  const p = WSL_SERVER_LOG
  if (p === '~') return os.homedir()
  if (p.startsWith('~/')) return path.join(os.homedir(), p.slice(2))
  return p
}

// Native Linux (not WSL) or macOS: the host runs the server itself, so the
// bootstrap can keep it in the foreground and we see it exit. Inside WSL the
// script must background it and park a keepalive instead (see the launcher).
const NATIVE_HOST = process.platform !== 'win32' && (() => {
  if (process.platform !== 'linux') return true
  try { return !/microsoft/i.test(fs.readFileSync('/proc/version', 'utf8')) } catch (e) { return true }
})()

// Auto-start the MindFlock server in WSL if it isn't already up, so the
// installed app is self-contained (no separate launcher). Overridable by env.
// The port the window is really on (MINDFLOCK_URL / --mindflock-url, e.g. a
// development server on :9000): the launcher's probe and EVERY local request
// the update code makes (fetchLocalJSON / postLocalJSON) use it, never 8765
// unless the URL says so (upd.localPort).
const PORT = upd.localPort(APP_URL)
// Empty means "whatever `wsl.exe` picks", i.e. the user's DEFAULT distro --
// which is the one the Windows installer (build/installer.nsh) puts the CLI
// into, and matches the backend's own default (settings.platform.wsl_distro).
// Hardcoding `Ubuntu` here would send the app looking in a distro the
// installer never touched. Set MINDFLOCK_WSL_DISTRO to pin one (`wsl -l -v`).
const WSL_DISTRO = process.env.MINDFLOCK_WSL_DISTRO || ''
// The `-d <distro>` fragment (with its trailing space) spliced into the
// wsl.exe command lines below, or nothing at all when unpinned.
const WSL_D = WSL_DISTRO ? '-d ' + WSL_DISTRO + ' ' : ''
// What the offline page calls it. It substitutes this into "runs inside WSL
// (...)", so an unpinned distro needs a phrase, not an empty string.
const WSL_DISTRO_LABEL = WSL_DISTRO || 'your default distro'
// Optional path to a MindFlock SOURCE CHECKOUT inside WSL (developer mode:
// runs `.venv/bin/python backend/web/run.py` from that checkout). When
// unset, the default is the INSTALLED CLI: the bootstrap script looks for
// `mindflock` on the login PATH (falling back to ~/.local/bin/mindflock, where
// the curl installer puts it) and runs `mindflock serve`. If neither exists,
// the script logs the install one-liner and the offline page guides the user.
const WSL_REPO = process.env.MINDFLOCK_REPO || ''

// Windows: drive the native engine or the WSL one (electron/engine.js has
// the rule). Decided once per launch, after the dev sandbox moved userData.
// WIN_NATIVE / WIN_WSL are both false on Linux and macOS.
function findNativeEngine() {
  return eng.findNativeEngine({
    env: process.env,
    home: os.homedir(),
    exists: (p) => fs.existsSync(p),
    // From home, not the app's install folder (where's first stop is the
    // current folder, and the app's own MindFlock.exe matches too).
    where: () => spawnSync('where', ['mindflock'],
      { windowsHide: true, encoding: 'utf8', timeout: 3000, cwd: os.homedir() }).stdout,
    self: process.execPath,
  })
}
const ENGINE = (() => {
  if (process.platform !== 'win32') return eng.decideEngine({ platform: process.platform })
  const userData = app.getPath('userData')
  let saved = ''
  try { saved = eng.readSavedChoice(fs.readFileSync(path.join(userData, 'engine.json'), 'utf8')) } catch (e) {}
  return eng.decideEngine({
    platform: 'win32',
    env: process.env,
    saved,
    nativePath: findNativeEngine(),
    wslHistory: eng.WSL_TRACES.some((f) => fs.existsSync(path.join(userData, f))),
  })
})()
const WIN_NATIVE = ENGINE.engine === 'native'
const WIN_WSL = ENGINE.engine === 'wsl'
// A native developer checkout (MINDFLOCK_REPO=C:\…): its venv's run.py.
const WIN_REPO = WIN_NATIVE ? WSL_REPO : ''
// The native server this app started (killed on quit: see 'will-quit').
let ownedServer = null

// Single-quote a string for POSIX sh so paths with spaces/quotes/$ survive
// being spliced into the bootstrap script: close the quote, emit an escaped
// literal quote, reopen ('\'' technique).
function shq(s) { return "'" + String(s).replace(/'/g, "'\\''") + "'" }

// The server-log path as a shell expression. The default is '~/…' and relies
// on tilde expansion, which single-quoting would kill — expand it as "$HOME"
// ourselves and quote only the tail. Anything else is quoted verbatim.
function shLogExpr(p) {
  if (p === '~') return '"$HOME"'
  if (p.startsWith('~/')) return '"$HOME"/' + shq(p.slice(2))
  return shq(p)
}

function startServerIfNeeded() {
  // Probe the port first; only spawn when nothing is answering (so we never
  // kill a server the user already started).
  const sock = net.connect({ host: '127.0.0.1', port: PORT })
  let settled = false
  const finish = (up) => {
    if (settled) return
    settled = true
    sock.destroy()
    if (up) return
    // Nothing is listening. Don't spawn if we already kicked one off recently --
    // it is probably still booting, and a second python would race for the port.
    if (Date.now() - lastSpawnAt < SPAWN_COOLDOWN_MS) return
    lastSpawnAt = Date.now()
    serverStart = { startedAt: lastSpawnAt, answered: false, exited: null }
    if (WIN_NATIVE) return startNativeServer()
    // Redirect the server's stdout+stderr to a WSL-side log (appended, with a
    // boot banner and a 2 MB cap) so a crash before the Python log module comes
    // up -- bad venv, import error, port bind -- is still diagnosable.
    const log = WSL_SERVER_LOG
    // What to launch (identical script on every platform; only the transport
    // into a shell differs):
    //  * developer mode (MINDFLOCK_REPO set): the source checkout's venv+run.py
    //  * default (installed mode): the `mindflock` CLI from the login PATH,
    //    falling back to ~/.local/bin/mindflock (where install.sh puts it).
    //    If it isn't installed, log the install one-liner instead of failing
    //    silently -- the offline page points the user at this log.
    const where = process.platform !== 'win32'
      ? 'on this machine'
      : WSL_DISTRO
        ? 'in this WSL distro (' + WSL_DISTRO + ')'
        : 'in your default WSL distro'
    // Detach the server into its OWN session via `setsid`, so it outlives THIS
    // bootstrap's wsl.exe session. Without it, a bootstrap that LOSES the flock
    // keepalive race below -- because a *previous*, now-serverless keepalive
    // still holds the lock -- exec-fails straight out of `flock -n`, tearing
    // its session down and SIGHUP-killing the serve it just backgrounded. An
    // orphaned keepalive then wedges auto-start permanently: the distro stays
    // up (the stale keepalive holds it) but every new serve dies before it can
    // bind, so the app sits on "Connecting…" forever (2026-07-27 WSL incident).
    // setsid puts serve in a new session immune to that teardown; the stale
    // keepalive now merely keeps the distro alive long enough for it to bind.
    // `command -v setsid` guards it: setsid ships with util-linux (present
    // wherever the flock keepalive is) but NOT on macOS, whose native path has
    // no keepalive and already detaches via spawn({detached}) -- there $SETSID
    // is empty and this collapses back to the original bare exec.
    // On a native host (Linux outside WSL, macOS) there is no keepalive race and
    // the bootstrap is our own child: skip setsid (spawn({detached}) already
    // gave it a session, and `setsid` would fork-and-exit under us) and keep
    // the server in the FOREGROUND, so the exec'd server IS the process we
    // spawned and its exit — a crash on boot — reaches the 'exit' handler
    // below, which is what turns "Starting…" into failed-to-start.
    const setsidPrefix = NATIVE_HOST ? 'SETSID=""; ' : 'SETSID="$(command -v setsid || true)"; '
    const redirect = ' </dev/null >>"$MF_LOG" 2>&1'
    const launch = WSL_REPO
      ? setsidPrefix + 'cd ' + shq(WSL_REPO)
        // Dev mode: bind the URL's port (from MINDFLOCK_URL, default 8765) and
        // force `local` so a machine whose persisted serve_mode is `tailscale`
        // doesn't silently expose the dev server on the LAN + demand an auth
        // token. A `.bat`/env PORT can't cross the Windows->WSL boundary, so the
        // port has to be spliced into the spawn command itself.
        + ' && exec $SETSID .venv/bin/python backend/web/run.py local ' + PORT + redirect
      : setsidPrefix
        + 'MF="$(command -v mindflock || true)";'
        + ' [ -z "$MF" ] && [ -x "$HOME/.local/bin/mindflock" ] && MF="$HOME/.local/bin/mindflock";'
        // cd "$HOME" first: wsl.exe starts the shell in the Windows cwd of the
        // app (C:\Program Files\MindFlock -> /mnt/c/...), and `mindflock serve`
        // manages whatever repo it is started from.
        + ' if [ -n "$MF" ]; then cd "$HOME"; exec $SETSID "$MF" serve' + redirect + ';'
        + ' else echo "mindflock is not installed ' + where + '."'
        // Pinned to this app's version, like the offline page's escape hatch.
        + ' && echo "Install it:  ' + fl.installCommand(INSTALL_REF) + '";'
        + ' fi'
    // Single-owner rule: NEVER kill whatever holds the port. The old `fuser -k`
    // here and the systemd unit's ExecStartPre=fuser -k SIGKILLed each other at
    // every distro boot (2026-07-14 reboot-loop incident). If a systemd unit is
    // enabled (checked via its enable symlink, which works even before the user
    // manager is up; installed mode only — a developer checkout binds its own
    // port) or something already answers on the port inside WSL, launch
    // nothing and just hold the distro open. See launch.js serverGuard.
    // The log path is spliced in ONCE, quoted (shLogExpr), into a shell var;
    // every later use goes through "$MF_LOG" so spaces/quotes in the path
    // can't split words or terminate the script mid-expression.
    // The trailing keepalive is the actual reboot-loop fix: WSL terminates the
    // distro shortly after its last client (this wsl.exe) exits, systemd-run
    // server and all. Parking a flock'ed sleep in the foreground keeps wsl.exe
    // connected so the distro -- and the server -- stay up; `-n` guarantees at
    // most one keepalive per distro (later bootstraps exit immediately).
    const script = 'MF_LOG=' + shLogExpr(log) + ';'
      + ' mkdir -p "$(dirname "$MF_LOG")";'
      + ' [ -f "$MF_LOG" ] && [ "$(wc -c < "$MF_LOG")" -gt 2000000 ] && : > "$MF_LOG";'
      + ' { echo "===== desktop bootstrap $(date) (port ' + PORT + ') =====";'
      // The systemd check is skipped for a developer checkout (WSL_REPO): it
      // serves its OWN port from the checkout, which the unit never binds, so
      // the check wedged the dev server off after every WSL restart. Native
      // host: foreground (the exec above replaces this shell with the server,
      // which inherits the log redirect). WSL: background + keepalive.
      + lnch.serverGuard({ port: PORT, devRepo: WSL_REPO, launch, nativeHost: NATIVE_HOST })
      + ' } >> "$MF_LOG" 2>&1;'
      // WSL detection via kernel string, not $WSL_DISTRO_NAME -- the env var is
      // only set in wsl.exe-launched sessions. macOS/native Linux exit here.
      + ' grep -qi microsoft /proc/version 2>/dev/null || exit 0;'
      + ' exec flock -n /tmp/.mindflock-wsl-keepalive sleep 2147483647'
    try {
      if (WIN_WSL) {
        // Windows with a WSL engine (native Windows returned above). The bootstrap is a real shell
        // script (it quotes paths for dirname/wc and prints a dated banner).
        // Threading its inner quotes through the VBS string literal AND the
        // wsl.exe `-c "..."` command line is hopeless: doubling " for VBS does
        // not escape it for the Windows CreateProcess tokenizer, so wsl.exe
        // closes the -c argument at the first inner quote and bash silently
        // runs a truncated fragment. Instead we base64-encode the whole script
        // and hand wsl.exe a payload that is pure [A-Za-z0-9+/=] with no
        // quotes or spaces, so only the single outer quote pair matters.
        // wsl.exe is also a console app, so spawning it directly (even with
        // windowsHide) flashes a command window -- launch it through
        // wscript.exe, a GUI-subsystem host, running a one-line VBS that
        // starts wsl hidden (window style 0).
        const b64 = Buffer.from(script, 'utf8').toString('base64')
        const cmd = 'echo ' + b64 + ' | base64 -d | bash'
        const vbs =
          'CreateObject("WScript.Shell").Run "wsl.exe ' + WSL_D +
          '-e bash --login -c " & Chr(34) & "' + cmd + '" & Chr(34), 0, False\r\n'
        const vbsPath = path.join(app.getPath('userData'), 'start-server.vbs')
        fs.writeFileSync(vbsPath, vbs, 'utf8')
        spawn('wscript.exe', ['//nologo', vbsPath],
          { windowsHide: true, detached: true, stdio: 'ignore' }).unref()
        console.log('[mindflock] starting WSL server (hidden); server log ->', log)
      } else {
        // Linux / macOS: the server runs natively -- spawn it detached
        // through a login shell so ~/.local/bin lands on PATH. unref() lets
        // the app quit without it, but the 'exit' event still arrives while
        // the app runs: a server that dies before the port answers is what
        // the offline page's failed-to-start state reports.
        const mine = serverStart
        const child = spawn('/bin/bash', ['--login', '-c', script],
          { detached: true, stdio: 'ignore' })
        child.unref()
        child.on('error', (e) => {
          if (serverStart !== mine) return
          mine.exited = { code: 127, signal: null, at: Date.now(), error: e && e.message }
          console.log('[mindflock] server bootstrap could not start:', e && e.message)
        })
        child.on('exit', (code, signal) => {
          if (serverStart !== mine || mine.answered) return
          mine.exited = { code: code == null ? 1 : code, signal: signal || null, at: Date.now() }
          if (NATIVE_HOST) console.log('[mindflock] server exited before answering: code', code, signal || '')
        })
        console.log('[mindflock] starting local server; server log ->', log)
      }
    } catch (e) {
      console.log('[mindflock] could not start server:', e && e.message)
    }
  }
  sock.once('connect', () => { serverStart.answered = true; finish(true) })
  sock.once('error', () => finish(false))
  sock.setTimeout(700, () => finish(false))
}

// Native Windows: spawn the server itself, hidden — the same log (banner,
// 2 MB cap), the same exit watch (a crash before the port answers is what the
// offline page's failed-to-start reports) as the Linux/macOS bootstrap. Not
// detached: with windowsHide and no inherited stdio libuv gives it a HIDDEN
// console, which every git/agent/bash child inherits (a detached server has
// none, and each console child would flash a window of its own).
function startNativeServer() {
  const mine = serverStart
  const logPath = serverLogPath()
  let fd = null
  try {
    fs.mkdirSync(path.dirname(logPath), { recursive: true })
    try { if (fs.statSync(logPath).size > 2000000) fs.truncateSync(logPath, 0) } catch (e) {}
    fd = fs.openSync(logPath, 'a')
    fs.writeSync(fd, '===== desktop bootstrap ' + new Date().toString() + ' (port ' + PORT + ') =====\n')
    const spec = eng.nativeServeCommand({
      exe: findNativeEngine(), repo: WIN_REPO, port: PORT, home: os.homedir(),
      exists: (p) => fs.existsSync(p),
    })
    if (!spec) {
      fs.writeSync(fd, 'mindflock is not installed on this computer.\n'
        + 'Install it (PowerShell):  ' + installCommandLine() + '\n')
      return
    }
    const child = spawn(spec.file, spec.args, {
      cwd: spec.cwd,
      env: eng.nativeServerEnv(process.env, os.homedir()),
      stdio: ['ignore', fd, fd],
      windowsHide: true,
    })
    ownedServer = child
    child.on('error', (e) => {
      if (ownedServer === child) ownedServer = null
      if (serverStart !== mine) return
      mine.exited = { code: 127, signal: null, at: Date.now(), error: e && e.message }
      console.log('[mindflock] native server could not start:', e && e.message)
    })
    child.on('exit', (code, signal) => {
      if (ownedServer === child) ownedServer = null
      if (serverStart !== mine || mine.answered) return
      mine.exited = { code: code == null ? 1 : code, signal: signal || null, at: Date.now() }
      console.log('[mindflock] server exited before answering: code', code, signal || '')
    })
    console.log('[mindflock] starting the native server (' + ENGINE.why + '):', spec.file,
      spec.args.join(' '), '; server log ->', logPath)
  } catch (e) {
    console.log('[mindflock] could not start the native server:', e && e.message)
  } finally {
    if (fd !== null) { try { fs.closeSync(fd) } catch (e) {} }
  }
}

// Stop native servers: the one we own (its whole tree), then any other
// `mindflock serve` — KILL_SERVER's pkill, by command line. The session host
// is left running, so sessions survive (as they survive tmux's clients).
function killNativeServer() {
  if (ownedServer && ownedServer.pid) {
    try { spawnSync('taskkill', eng.taskkillArgs(ownedServer.pid), { windowsHide: true, timeout: 10000 }) } catch (e) {}
  }
  try {
    spawn('powershell.exe', eng.powershellEncodedArgs(eng.killServerScript()),
      { windowsHide: true, stdio: 'ignore' })
  } catch (e) {
    console.log('[mindflock] could not stop the native server:', e && e.message)
  }
}

// ---------------------------------------------------------------------------
// Offline diagnostics. The offline page polls `diag:get` so it can say WHY
// the UI can't load instead of dumping shell commands on the user:
//   checking       probe in flight (or never run)
//   starting       environment is fine -- the server is just booting
//   not-installed  WSL / this machine answers but mindflock isn't installed
//   wsl-down       wsl.exe hung (a genuinely wedged WSL) -- offer a WSL restart
//   wsl-setup      wsl.exe runs but has no usable distro -- WSL is only
//                  partially set up (`wsl --install` done but no distro, or a
//                  reboot still pending); guide the user to FINISH WSL setup
//                  rather than uselessly restarting it
//   wsl-missing    wsl.exe itself is absent (WSL was never installed)
// The probe runs a tiny script that exits 0 (ready) or 42 (not installed).
// On Windows it rides the same hidden wscript + base64 transport as the
// launcher above (spawning wsl.exe directly flashes a console window), and
// the answer comes back through WScript.Quit as the process exit code -- no
// stdout parsing, no temp files. A stopped-but-healthy distro cold-boots
// when probed, so the timeout is generous; only a genuinely wedged WSL
// (hung vmcompute etc.) lands in wsl-down.
const DIAG_PROBE_TIMEOUT_MS = 20000
const DIAG_STALE_MS = 8000
let diag = { state: 'checking', detail: '', distro: WSL_DISTRO_LABEL, platform: process.platform, engine: ENGINE.engine }
let diagAt = 0
let diagInFlight = false

function diagProbeScript() {
  // Mirrors the launcher's lookup: dev checkout when MINDFLOCK_REPO is set,
  // otherwise the installed CLI on the login PATH or ~/.local/bin.
  return WSL_REPO
    ? '[ -x ' + shq(WSL_REPO + '/.venv/bin/python') + ' ] && exit 0; exit 42'
    : 'command -v mindflock >/dev/null 2>&1 && exit 0;'
      + ' [ -x "$HOME/.local/bin/mindflock" ] && exit 0; exit 42'
}

function setDiag(state, detail) {
  diag = { state, detail: detail || '', distro: WSL_DISTRO_LABEL, platform: process.platform, engine: ENGINE.engine }
  diagAt = Date.now()
  console.log('[mindflock] diag:', state, detail || '')
}

// Native Windows: does the engine on disk still run? '' when it does (or the
// probe couldn't tell), else why not — see eng.engineHealthCommand. Never
// rejects. `engineBroken` keeps the last answer for the offline page.
let engineBroken = ''
function probeNativeEngine(timeoutMs) {
  return new Promise((resolve) => {
    const spec = eng.engineHealthCommand({ exe: findNativeEngine(), repo: WIN_REPO })
    if (!spec) return resolve('mindflock.exe is missing')
    let out = ''
    let settled = false
    let timer = null
    const finish = (code) => {
      if (settled) return
      settled = true
      if (timer) clearTimeout(timer)
      resolve(eng.engineHealthVerdict(code, out))
    }
    let child
    try {
      child = spawn(spec.file, spec.args, {
        cwd: spec.cwd || os.homedir(),
        env: eng.nativeServerEnv(process.env, os.homedir()),
        stdio: ['ignore', 'pipe', 'pipe'],
        windowsHide: true,
      })
    } catch (e) { return finish(null) }
    const take = (d) => { out = (out + d).slice(-4000) }
    child.stdout.on('data', take)
    child.stderr.on('data', take)
    child.on('error', () => finish(null))
    child.on('exit', (code) => finish(code))
    timer = setTimeout(() => { try { child.kill() } catch (e) {} finish(null) }, timeoutMs || 30000)
  })
}

function refreshDiag() {
  if (diagInFlight || Date.now() - diagAt < DIAG_STALE_MS) return
  diagInFlight = true
  const done = (state, detail) => { diagInFlight = false; setDiag(state, detail) }
  if (WIN_NATIVE) {
    // No WSL to probe: the engine is there or it isn't — and when it is,
    // whether it still runs (a half-deleted venv answers `--version` with
    // "No module named 'backend'"; the offline page then offers the repair
    // instead of a server log full of ImportErrors).
    const there = WIN_REPO
      ? fs.existsSync(path.join(WIN_REPO, '.venv', 'Scripts', 'python.exe'))
      : !!findNativeEngine()
    if (!there) return done('not-installed')
    if (install.state === 'running') return done('starting')
    probeNativeEngine(20000).then((why) => {
      engineBroken = why
      done(why ? 'engine-broken' : 'starting', why)
    })
    return
  }
  const win32 = WIN_WSL
  try {
    let child
    if (win32) {
      const b64 = Buffer.from(diagProbeScript(), 'utf8').toString('base64')
      const cmd = 'echo ' + b64 + ' | base64 -d | bash'
      const vbs = 'On Error Resume Next\r\n'
        + 'rc = CreateObject("WScript.Shell").Run("wsl.exe ' + WSL_D
        + '-e bash --login -c " & Chr(34) & "' + cmd + '" & Chr(34), 0, True)\r\n'
        + 'If Err.Number <> 0 Then rc = 43\r\n'
        + 'WScript.Quit rc\r\n'
      const vbsPath = path.join(app.getPath('userData'), 'probe-wsl.vbs')
      fs.writeFileSync(vbsPath, vbs, 'utf8')
      child = spawn('wscript.exe', ['//nologo', vbsPath],
        { windowsHide: true, stdio: 'ignore' })
    } else {
      child = spawn('/bin/bash', ['--login', '-c', diagProbeScript()], { stdio: 'ignore' })
    }
    let settled = false
    const timer = setTimeout(() => {
      if (settled) return
      settled = true
      try { child.kill() } catch (e) {}
      // On Windows a hang here IS the symptom we're diagnosing (wedged WSL
      // never returns). Elsewhere a stuck login shell says nothing useful.
      done(win32 ? 'wsl-down' : 'starting',
        win32 ? 'WSL did not respond within ' + (DIAG_PROBE_TIMEOUT_MS / 1000) + ' seconds.' : '')
    }, DIAG_PROBE_TIMEOUT_MS)
    child.on('error', () => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      done(win32 ? 'wsl-missing' : 'starting')
    })
    child.on('exit', (code) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      if (code === 0) return done('starting')
      if (code === 42) return done('not-installed')
      if (!win32) return done('starting')       // odd login shell; let the retry loop work
      if (code === 43) return done('wsl-missing')
      // wsl.exe ran but our bash never did (nonzero, and not our 42). That
      // almost always means WSL has no usable distro -- it's only partially
      // set up (no distribution installed, or a reboot after `wsl --install`
      // still pending). A genuinely wedged WSL HANGS and is caught by the
      // timeout above (-> wsl-down). So send the user to finish WSL setup,
      // not to the "Restart WSL" button, which can't conjure a distro.
      done('wsl-setup', 'wsl.exe exited with code ' + code + '.')
    })
  } catch (e) {
    done(win32 ? 'wsl-down' : 'starting', e && e.message)
  }
}

// The server-start view the offline page shows alongside the probe's verdict:
// what we know about the spawned process plus the tail of its log, so
// "Starting…" can show the log after 10 s and a boot crash reads as one.
function startStatus() {
  const logPath = serverLogPath()
  const tail = logPath ? fl.readLogTail(fs, logPath, fl.TAIL_LINES) : []
  const view = fl.resolveStartView(diag.state, serverStart)
  return {
    startedAt: serverStart.startedAt,
    answered: serverStart.answered,
    exited: serverStart.exited,
    view: view.state,
    showTail: view.showTail,
    tail,
    logPath: logPath || WSL_SERVER_LOG,
    // "Try again" respawns the server; only meaningful where we watch it.
    canRetry: !WIN_WSL,
  }
}

ipcMain.handle('diag:get', () => {
  refreshDiag()
  return Object.assign({}, diag, { start: startStatus(), agents: cardAgents() })
})

// Everything the offline page can copy for a bug report, in one text blob.
function diagnosticsText() {
  const lp = (() => { try { return logger.paths().file } catch (e) { return '' } })()
  const s = startStatus()
  return fl.formatDiagnostics({
    version: app.getVersion(),
    platform: process.platform,
    arch: process.arch,
    appUrl: APP_URL,
    diagState: diag.state,
    diagDetail: diag.detail,
    start: s,
    tail: serverLogPath() ? fl.readLogTail(fs, serverLogPath(), 40) : [],
    logPath: s.logPath,
    mainLog: lp,
    installLines: install.lines.slice(-40),
  })
}

// Offline-page actions beyond the probe (the page's buttons):
//   retry-start       failed-to-start → respawn the server now (no cooldown)
//   copy-diagnostics  put diagnosticsText() on the clipboard
//   brew-install      needs-homebrew → run Homebrew's installer, then continue
//   brew-skip         needs-homebrew, or Homebrew's installer running in
//                     Terminal → continue the engine install without it
//   xcode-reopen      waiting on Apple's developer tools → open its installer again
//   open-logs         the app's own log folder (what Ctrl+Shift+O opens)
//   retry-load        the server-error page's Retry: load the sending
//                     window's own page now (main window or pop-out)
//   firstrun-agent:<id> / firstrun-step:<n> / firstrun-skip
//                     the first-run card's choices (see firstRunCard)
ipcMain.handle('diag:action', (_e, name) => {
  const card = cardAction(name)
  if (card) return card
  switch (String(name || '')) {
    case 'retry-load': {
      const reload = _e && _e.sender ? pageLoaders.get(_e.sender) : null
      if (!reload) return { ok: false, error: 'no window' }
      reload()
      return { ok: true }
    }
    case 'retry-start':
      lastSpawnAt = 0
      diagAt = 0
      serverStart = { startedAt: 0, answered: false, exited: null }
      startServerIfNeeded()
      refreshDiag()
      if (win && !win.isDestroyed()) scheduleRetry()
      return { ok: true }
    case 'copy-diagnostics': {
      const text = diagnosticsText()
      try { clipboard.writeText(text) } catch (e) { return { ok: false, text } }
      return { ok: true, text }
    }
    case 'brew-install':
      return { ok: installHomebrew() }
    case 'brew-skip':
      return { ok: skipHomebrew() }
    case 'xcode-reopen':
      return { ok: reopenXcodeInstaller() }
    case 'open-logs':
      return openLogFolder().then((err) => ({ ok: !err }))
    default:
      return { ok: false, error: 'unknown action' }
  }
})

// The app's own log folder in Finder/Explorer: Ctrl+Shift+O, and the offline
// page's "Open log folder". Resolves '' when it opened, else the reason.
function openLogFolder() {
  let dir = ''
  try { dir = logger.paths().dir } catch (e) { /* no log dir */ }
  if (!dir) return Promise.resolve('no log folder')
  return shell.openPath(dir).catch((e) => String((e && e.message) || e || 'failed'))
}

// Reveal a file in Finder/Explorer (Settings → System logs "open in Finder").
// showItemInFolder opens the containing folder with the file selected.
ipcMain.handle('shell:show-item', (_e, p) => {
  const target = String(p || '').trim()
  if (!target) return { ok: false, error: 'no path' }
  // The engine can live on a different host than this shell — the common case
  // is the server running inside WSL while the app runs on Windows, so the log
  // path it reports ("/tmp/mindflock.log") is a Linux path Explorer can't reach.
  // showItemInFolder fails SILENTLY there (path.resolve turns it into a bogus
  // C:\tmp\… , nothing opens, and it never throws), which left the click doing
  // nothing at all. Guard on the file actually being reachable from THIS machine
  // and otherwise report failure so the renderer falls back to copying the path.
  let resolved
  try { resolved = path.resolve(target) } catch (e) { return { ok: false, error: 'bad path' } }
  if (!fs.existsSync(resolved)) return { ok: false, error: 'not on this machine' }
  try {
    shell.showItemInFolder(resolved)
    return { ok: true }
  } catch (e) {
    return { ok: false, error: String((e && e.message) || e) }
  }
})

// One-click recovery for a wedged WSL: `wsl --shutdown` stops the utility VM
// (the offline page warns that this closes anything else running in WSL),
// then the normal launcher cold-boots the distro and the server again.
ipcMain.handle('diag:restart-wsl', async () => {
  if (!WIN_WSL) return { ok: false }
  setDiag('checking', 'Restarting WSL…')
  await new Promise((resolve) => {
    try {
      const vbs = 'On Error Resume Next\r\n'
        + 'CreateObject("WScript.Shell").Run "wsl.exe --shutdown", 0, True\r\n'
        + 'WScript.Quit 0\r\n'
      const vbsPath = path.join(app.getPath('userData'), 'restart-wsl.vbs')
      fs.writeFileSync(vbsPath, vbs, 'utf8')
      const child = spawn('wscript.exe', ['//nologo', vbsPath],
        { windowsHide: true, stdio: 'ignore' })
      const timer = setTimeout(() => { try { child.kill() } catch (e) {}; resolve() }, 15000)
      child.on('exit', () => { clearTimeout(timer); resolve() })
      child.on('error', () => { clearTimeout(timer); resolve() })
    } catch (e) { resolve() }
  })
  lastSpawnAt = 0     // shutdown killed any half-booted server; respawn now
  diagAt = 0          // and re-probe immediately instead of serving stale wsl-down
  startServerIfNeeded()
  refreshDiag()
  return { ok: true }
})

// ---------------------------------------------------------------------------
// One-click engine install. The desktop app is only the client; the engine is
// the `mindflock` CLI that install.sh puts on the machine (uv + the Python
// package). The Windows NSIS installer runs that script at install time, but a
// macOS .dmg is a drag-copy with no post-install hook and an AppImage is never
// "installed" at all -- so on those platforms first launch offers the same
// install as a button instead of printing a curl for the user to paste.
//
// The script is BUNDLED (electron-builder `extraResources`), never fetched:
// the app runs the exact install.sh from its own build, so there is no remote
// shell script to 404, MITM, or drift out of sync with the app.
//
// Output is a ring buffer HERE, in the main process, which the offline page
// polls -- it is not pushed to the renderer. An install runs for minutes, and
// the page can be torn down under it at any point (a renderer crash, or the
// window being reloaded onto the app the moment the server answers), so
// anything the user must keep seeing has to outlive the renderer.
//
// MINDFLOCK_INSTALL_SCRIPT overrides the path -- point it at a stub to
// exercise this flow without actually reinstalling the engine.
const INSTALL_SCRIPT = process.env.MINDFLOCK_INSTALL_SCRIPT || (app.isPackaged
  ? path.join(process.resourcesPath, WIN_NATIVE ? 'install.ps1' : 'install.sh')
  : path.join(__dirname, '..', WIN_NATIVE ? 'install.ps1' : 'install.sh'))

// Pin the CLI to this app's version, exactly as build/installer.nsh does, so
// the engine and the shell that talks to it are the same release. An
// unpackaged dev run has no meaningful tag, so it tracks main.
const INSTALL_REF = app.isPackaged ? 'v' + app.getVersion() : 'main'

// The manual install line for this engine (the offline page's escape hatch).
function installCommandLine() {
  return WIN_NATIVE ? eng.installCommandPs(INSTALL_REF) : fl.installCommand(INSTALL_REF)
}

const INSTALL_LOG_MAX = 400
// Last line the Windows install writes: wscript's exit code is the launcher's,
// not the script's, so the real status has to travel in the log itself.
const INSTALL_SENTINEL = 'MINDFLOCK_INSTALL_EXIT='
const INSTALL_TIMEOUT_MS = 30 * 60 * 1000
const ANSI_RE = /\x1b\[[0-9;]*m/g

// state: idle | running | done | failed. `waiting` names what a running install
// is waiting on before the script itself starts, so the offline page can say so:
//   homebrew        macOS without Homebrew: the page asks Install / Skip
//   homebrew-run    Homebrew's installer is running in Terminal; polling for brew
//   xcode           Apple's Command Line Tools installer is open; polling for it
let install = { state: 'idle', code: null, lines: [], waiting: '' }
let installTicker = null
// The poll in flight for a `waiting` step (pollUntil promise; .stop() cancels).
let installPoll = null
// Set by the page's "Skip" on needs-homebrew: don't ask again this install.
let brewSkipped = false

// FIRST-RUN CONTINUATION. The engine install above runs the read-only doctor
// (there is no terminal behind a GUI), so tmux and the agent CLI are still
// missing when it finishes. When the install was the offline page's first-run
// one (not an update) AND this launch never reached the app before (see the
// first-launch marker by appUrl), the app opens with `?setup=1`: the web UI
// opens its setup checklist, whose Dependencies step has the one "Install …"
// button that installs them all (one password prompt) — instead of dropping
// the user on an empty grid to go and find it. Cleared once the app page has
// loaded with it.
let firstRunDeps = false

function toLines(s) {
  return String(s).replace(ANSI_RE, '').replace(/\r/g, '\n').split('\n')
    .map((l) => l.trimEnd()).filter((l) => l !== '')
}

function installLog(chunk) {
  install.lines = install.lines.concat(toLines(chunk)).slice(-INSTALL_LOG_MAX)
}

function installFinish(code) {
  if (install.state !== 'running') return
  if (installTicker) { clearInterval(installTicker); installTicker = null }
  if (installPoll) { try { installPoll.stop() } catch (e) {}; installPoll = null }
  install.code = code
  install.state = code === 0 ? 'done' : 'failed'
  console.log('[mindflock] engine install finished, code', code)
  // The CLI exists now, so the cached "not-installed" diagnosis and the spawn
  // cooldown are both stale -- clear them so the very next retry probes fresh
  // and starts the server, instead of sitting on the offline page for another
  // cooldown window after a successful install.
  diagAt = 0
  lastSpawnAt = 0
  // The engine on disk just changed, so the update verdict is stale. Clear it;
  // the next successful load re-checks (until the server restarts it still
  // reports the OLD version, which is what the toast already told the user).
  engineNotice = null
  if (code === 0 && install.firstRun) firstRunDeps = true
  if (code === 0) engineBroken = ''
  // An update run (updateEverything) restarts the server itself once the
  // engine is in place; starting one here would be a second start racing it.
  if (code === 0 && updateRun.state !== 'running') startServerIfNeeded()
}

// macOS ships /usr/bin/git as a stub that does nothing but pop Apple's Command
// Line Tools installer, so `command -v git` succeeds on a machine where git
// cannot actually run. xcode-select -p is the honest check and pops nothing.
function hasXcodeCLT() {
  return fl.hasXcodeCLT((cmd, args) => spawnSync(cmd, args, { stdio: 'ignore' }).status)
}

// Homebrew's official install command, run in Terminal.app: its installer is
// interactive (press RETURN, then sudo asks for the password), and a GUI app has
// no terminal to offer it. We write it as a .command file and `open` it, which
// Terminal runs — no AppleScript, so no Automation permission prompt.
const BREW_INSTALL_CMD =
  '/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'

function installHomebrew() {
  if (install.state !== 'running' || install.waiting !== 'homebrew') return false
  const file = path.join(app.getPath('userData'), 'install-homebrew.command')
  try {
    fs.writeFileSync(file,
      '#!/bin/bash\n'
      + 'echo "MindFlock: installing Homebrew (it asks for your password)."\n'
      + 'echo\n'
      + BREW_INSTALL_CMD + '\n'
      + 'echo\n'
      + 'echo "Done — you can close this window. MindFlock carries on by itself."\n',
      { mode: 0o755 })
    fs.chmodSync(file, 0o755)   // writeFileSync keeps an existing file's mode
    spawn('open', ['-a', 'Terminal', file], { stdio: 'ignore', detached: true }).unref()
  } catch (e) {
    installLog('could not open Terminal for the Homebrew installer: ' + (e && e.message))
    installLog('Install it yourself from https://brew.sh, then press Install again.')
    installFinish(1)
    return true
  }
  install.waiting = 'homebrew-run'
  installLog('Homebrew is installing in Terminal — it asks for your password there.')
  installLog('MindFlock continues on its own once brew is in place.')
  installPoll = fl.pollUntil(() => !!fl.findBrew(fs), { intervalMs: XCODE_POLL_MS, timeoutMs: XCODE_WAIT_MS })
  installPoll.then((ok) => {
    installPoll = null
    if (install.state !== 'running' || install.waiting !== 'homebrew-run') return
    install.waiting = ''
    if (!ok) {
      installLog('Still no Homebrew after ' + (XCODE_WAIT_MS / 60000) + ' minutes.')
      installLog('Finish the Terminal window (or install it from https://brew.sh), then press Try again.')
      return installFinish(1)
    }
    installLog('Homebrew installed — continuing.')
    darwinPreflight()
  })
  return true
}

// Also while Homebrew's installer runs in Terminal ('homebrew-run'): closing
// that window early otherwise left the page waiting out the full 30 minutes.
function skipHomebrew() {
  if (install.state !== 'running') return false
  if (install.waiting !== 'homebrew' && install.waiting !== 'homebrew-run') return false
  if (installPoll) { try { installPoll.stop() } catch (e) {}; installPoll = null }
  brewSkipped = true
  install.waiting = ''
  installLog('Continuing without Homebrew (tmux can be installed later from Setup).')
  darwinPreflight()
  return true
}

// The trigger for Apple's Command Line Tools installer window.
function openXcodeInstaller() {
  try {
    spawn('xcode-select', ['--install'], { stdio: 'ignore', detached: true }).unref()
  } catch (e) { installLog('could not open it: run  xcode-select --install') }
}

// The page's "Open Apple's installer again", for a window closed by mistake:
// the same trigger, and the wait already running carries on.
function reopenXcodeInstaller() {
  if (install.state !== 'running' || install.waiting !== 'xcode') return false
  installLog('Opening Apple’s installer again.')
  openXcodeInstaller()
  return true
}

// Apple's CLT installer takes 5-20 minutes and says nothing when it is done.
const XCODE_POLL_MS = 5000
const XCODE_WAIT_MS = 30 * 60 * 1000

// macOS, before running install.sh: Homebrew (tmux comes from it) and Apple's
// Command Line Tools (git). Each step either continues straight away or parks
// the install in a `waiting` state the page shows, and re-enters here when it
// clears — so pressing one button really does finish the whole job.
function darwinPreflight() {
  if (install.state !== 'running') return
  if (!brewSkipped && !fl.findBrew(fs)) {
    install.waiting = 'homebrew'
    installLog('Homebrew isn’t installed. MindFlock installs tmux with it.')
    return
  }
  if (!hasXcodeCLT()) {
    // Wait for Apple's installer instead of failing: the user would otherwise
    // come back 15 minutes later to a red transcript and a second button to
    // press. The install stays 'running' throughout.
    installLog('Apple is installing developer tools (git) — finish its window.')
    installLog('MindFlock will continue on its own when it’s done.')
    openXcodeInstaller()
    install.waiting = 'xcode'
    installPoll = fl.pollUntil(hasXcodeCLT, { intervalMs: XCODE_POLL_MS, timeoutMs: XCODE_WAIT_MS })
    installPoll.then((ok) => {
      installPoll = null
      if (install.state !== 'running' || install.waiting !== 'xcode') return
      install.waiting = ''
      if (!ok) {
        installLog('Still no developer tools after ' + (XCODE_WAIT_MS / 60000)
          + ' minutes. Finish Apple’s installer (or run  xcode-select --install ),')
        installLog('then press Try again.')
        return installFinish(1)
      }
      installLog('Developer tools installed — continuing.')
      runUnixInstaller(install.env)
    })
    return
  }
  runUnixInstaller(install.env)
}

// Linux / macOS: run the bundled install.sh. --login so ~/.local/bin (where uv
// and the CLI land) is on PATH for the doctor step at the end of the script.
// Native Windows: the bundled install.ps1, hidden, piped the same way.
function runUnixInstaller(envAdds) {
  try {
    const child = WIN_NATIVE
      ? spawn('powershell.exe', eng.powershellFileArgs(INSTALL_SCRIPT), {
        env: Object.assign({ PYTHONIOENCODING: 'utf-8' }, process.env, envAdds),
        stdio: ['ignore', 'pipe', 'pipe'],
        windowsHide: true,
      })
      : spawn('/bin/bash', ['--login', INSTALL_SCRIPT], {
        env: Object.assign({}, process.env, envAdds),
        stdio: ['ignore', 'pipe', 'pipe'],
      })
    child.stdout.on('data', installLog)
    child.stderr.on('data', installLog)
    child.on('error', (e) => {
      installLog('could not run the installer: ' + (e && e.message))
      installFinish(1)
    })
    child.on('exit', (code) => installFinish(code == null ? 1 : code))
    const killAt = setTimeout(() => {
      if (install.state !== 'running') return
      installLog('installer timed out after ' + (INSTALL_TIMEOUT_MS / 60000) + ' minutes.')
      try { child.kill() } catch (e) {}
      installFinish(1)
    }, INSTALL_TIMEOUT_MS)
    child.on('close', () => clearTimeout(killAt))
  } catch (e) {
    installLog('could not run the installer: ' + (e && e.message))
    installFinish(1)
  }
}

// `opts.firstRun`: the offline page's first-run install (see firstRunDeps).
function startInstall(ref, opts) {
  ref = ref || INSTALL_REF   // default: this app's pinned version (first install)
  if (install.state === 'running') return { started: false }
  install = {
    state: 'running', code: null, lines: [], waiting: '', env: null,
    firstRun: !!(opts && opts.firstRun),
  }
  brewSkipped = false
  installLog('=== installing the MindFlock engine (' + ref + ') ===')

  if (!fs.existsSync(INSTALL_SCRIPT)) {
    installLog(path.basename(INSTALL_SCRIPT) + ' is missing from this build: ' + INSTALL_SCRIPT)
    installFinish(1)
    return { started: true }
  }

  // Environment shared by both transports.
  //   MINDFLOCK_INSTALL_REF   pin the engine to this app's version
  //   MINDFLOCK_NONINTERACTIVE  there is no controlling terminal behind a GUI
  //     app, so force `mindflock doctor`'s read-only report; its --fix mode
  //     would sit waiting on y/n prompts nobody can answer.
  //   MINDFLOCK_INSTALL_NO_RESTART  this app restarts the server itself after
  //     an engine update (restartServer); install.sh restarting it first
  //     would be a second restart racing that one.
  //   MINDFLOCK_INSTALL_STOP_SERVER  native Windows: install.ps1 stops the
  //     running server between building the new engine (beside the old one)
  //     and swapping it in, so nothing serves while the venv moves; this app
  //     starts it again (docs/windows.md, "Updating the engine on Windows").
  const envAdds = {
    MINDFLOCK_INSTALL_REF: ref,
    MINDFLOCK_NONINTERACTIVE: '1',
    MINDFLOCK_INSTALL_NO_RESTART: '1',
  }
  if (WIN_NATIVE) envAdds.MINDFLOCK_INSTALL_STOP_SERVER = '1'

  if (!WIN_WSL) {
    install.env = envAdds
    if (process.platform === 'darwin') darwinPreflight()
    else runUnixInstaller(envAdds)
    return { started: true }
  }

  // Windows: the engine installs INSIDE WSL, reached through the same hidden
  // wscript transport the launcher and the probe use (spawning wsl.exe
  // directly flashes a console window). Nothing can be piped back through
  // that, so the WSL side redirects the whole run to a log on the WINDOWS
  // filesystem -- wslpath turns the Windows paths into /mnt/c ones -- and we
  // tail that file below.
  const winLog = path.join(app.getPath('userData'), 'engine-install.log')
  try { fs.writeFileSync(winLog, '') } catch (e) {}
  // A Windows-built bundle can ship install.sh with CRLF line endings, which
  // dash/bash inside WSL refuse to run ("set: Illegal option -" on `set -eu`).
  // Copy it to a temp file with the CRs stripped and run that, so the engine
  // install works even if a build slipped through without LF normalization.
  const script =
    'L="$(wslpath -a ' + shq(winLog) + ')";'
    + ' S="$(wslpath -a ' + shq(INSTALL_SCRIPT) + ')";'
    + ' T="$(mktemp)"; tr -d "\\r" < "$S" > "$T";'
    + ' { MINDFLOCK_INSTALL_REF=' + shq(ref) + ' MINDFLOCK_NONINTERACTIVE=1'
    + ' MINDFLOCK_INSTALL_NO_RESTART=1 sh "$T";'
    + ' echo "' + INSTALL_SENTINEL + '$?"; } > "$L" 2>&1;'
    + ' rm -f "$T"'
  try {
    const b64 = Buffer.from(script, 'utf8').toString('base64')
    const cmd = 'echo ' + b64 + ' | base64 -d | bash'
    const vbs =
      'CreateObject("WScript.Shell").Run "wsl.exe ' + WSL_D +
      '-e bash --login -c " & Chr(34) & "' + cmd + '" & Chr(34), 0, False\r\n'
    const vbsPath = path.join(app.getPath('userData'), 'install-engine.vbs')
    fs.writeFileSync(vbsPath, vbs, 'utf8')
    spawn('wscript.exe', ['//nologo', vbsPath],
      { windowsHide: true, detached: true, stdio: 'ignore' }).unref()
  } catch (e) {
    installLog('could not start the WSL installer: ' + (e && e.message))
    installFinish(1)
    return { started: true }
  }

  // Re-read the log each tick and rebuild the line list rather than tracking a
  // byte offset: the file is small, and a partial trailing line then simply
  // completes itself on the next pass instead of being logged twice.
  const header = install.lines.slice()
  const startedAt = Date.now()
  installTicker = setInterval(() => {
    let text = ''
    try { text = fs.readFileSync(winLog, 'utf8') } catch (e) { text = '' }
    const end = text.indexOf(INSTALL_SENTINEL)
    const body = end >= 0 ? text.slice(0, end) : text
    install.lines = header.concat(toLines(body)).slice(-INSTALL_LOG_MAX)
    if (end >= 0) {
      const m = /MINDFLOCK_INSTALL_EXIT=(-?\d+)/.exec(text)
      return installFinish(m ? Number(m[1]) : 1)
    }
    if (Date.now() - startedAt > INSTALL_TIMEOUT_MS) {
      installLog('installer timed out after ' + (INSTALL_TIMEOUT_MS / 60000) + ' minutes.')
      installFinish(1)
    }
  }, 1000)
  return { started: true }
}

ipcMain.handle('install:start', () => startInstall(null, { firstRun: true }))
ipcMain.handle('install:state', () => ({
  state: install.state,
  code: install.code,
  lines: install.lines,
  waiting: install.waiting || '',
  // The manual escape hatch the offline page shows when an install fails.
  command: installCommandLine(),
  // The first-run card's choices, so a reloaded page opens where it was.
  card: Object.assign({}, firstRunCard),
}))

// ---------------------------------------------------------------------------
// THE FIRST-RUN CARD (SPEC §10.1). On a computer without the engine the
// offline page is step 1 of the first run: the person picks the agent while
// the engine installs underneath (the first click on a tile or Continue
// starts it), then waits on step 2 until the app opens and carries on there.
//
// What the person chose lives here, in main, beside the install: the page
// can be reloaded under it, and the app URL hands it over once the server
// answers (appUrl: `fr_step`, `fr_agent`, `fr_skip`, only with the `?setup=1`
// hand-off, so only on the launch that installed the engine).
//   active   the card was used (a tile, Continue or Skip setup)
//   agent    the agent picked on step 1 ('' = the card's default)
//   step     where the card is: 1 or 2 (step 2 waits for the app)
//   skipped  Skip setup / Esc: the app opens on Terminals, no card
let firstRunCard = { active: false, agent: '', step: 1, skipped: false }

// The page's choices arrive as action names: 'firstrun-agent:codex',
// 'firstrun-step:2', 'firstrun-skip'. Returns null for any other action.
function cardAction(name) {
  const m = /^firstrun-(agent|step|skip)(?::([a-z0-9-]{1,32}))?$/.exec(String(name || ''))
  if (!m) return null
  const card = Object.assign({}, firstRunCard, { active: true })
  if (m[1] === 'agent') {
    if (!CARD_AGENTS.some((a) => a.id === m[2])) return { ok: false, error: 'unknown agent' }
    card.agent = m[2]
  } else if (m[1] === 'step') {
    if (m[2] !== '1' && m[2] !== '2') return { ok: false, error: 'bad step' }
    card.step = Number(m[2])
  } else {
    card.skipped = true
  }
  firstRunCard = card
  return { ok: true, card: Object.assign({}, card) }
}

// The query the app opens with after the first-run install: where the card
// was, so the app's own card opens on the same step with the same agent (or
// not at all, after Skip setup). Empty unless the `?setup=1` hand-off is owed.
// Step 2 only for an agent already on this computer: one that still has to
// be installed opens on step 1, picked, where the app's agent step installs
// it and signs it in (this page can't).
function cardQuery(card, owed, agents) {
  if (!owed || !card || !card.active) return {}
  if (card.skipped) return { fr_skip: '1' }
  const picked = (agents || []).find((a) => a.id === card.agent)
  const step = card.step === 2 && picked && picked.found === true ? 2 : 1
  const q = { fr_step: String(step) }
  if (card.agent) q.fr_agent = card.agent
  return q
}

// Step 1's tiles before the engine exists. The agents are the four the card
// leads with; the rest are a click away in the app ("Show all") once it is
// up. Whether one is on this computer is read from the folders agent
// installers put their command in (no command runs, nothing is asked):
// Windows keeps its agents inside the engine's world (WSL or the native
// engine's own tools), so there they show no state.
const CARD_AGENTS = [
  { id: 'claude', name: 'Claude Code', bin: 'claude', logo: 'claude.svg' },
  { id: 'codex', name: 'Codex', bin: 'codex', logo: 'codex.svg' },
  { id: 'gemini', name: 'Gemini CLI', bin: 'gemini', logo: 'gemini.png' },
  { id: 'opencode', name: 'OpenCode', bin: 'opencode', logo: 'opencode.png' },
]

// Where an agent's command lands: the PATH this app was given, then the
// usual user and Homebrew folders a GUI app's PATH leaves out.
function agentBinDirs(env, home) {
  const dirs = String((env && env.PATH) || '').split(path.delimiter).filter(Boolean)
  for (const d of ['.local/bin', '.npm-global/bin', '.bun/bin', '.volta/bin', '.claude/local',
    '.opencode/bin', 'bin']) dirs.push(path.join(home, d))
  dirs.push('/opt/homebrew/bin', '/usr/local/bin', '/usr/bin')
  return Array.from(new Set(dirs))
}

// The tiles: [{ id, name, found, logo }] — `found` null where it isn't
// looked for (Windows), `logo` a file URL ('' when the build has none).
// `exists` is fs.existsSync; `logoDir` holds the agents' logo files.
function listCardAgents({ platform, env, home, exists, logoDir }) {
  const dirs = platform === 'win32' ? null : agentBinDirs(env, home)
  return CARD_AGENTS.map((a) => {
    let found = null
    if (dirs) {
      found = false
      for (const d of dirs) {
        try { if (exists(path.join(d, a.bin))) { found = true; break } } catch (e) { /* unreadable */ }
      }
    }
    let logo = ''
    try {
      const f = logoDir ? path.join(logoDir, a.logo) : ''
      if (f && exists(f)) logo = require('url').pathToFileURL(f).href
    } catch (e) { logo = '' }
    return { id: a.id, name: a.name, found, logo }
  })
}

// The real logo files: shipped beside install.sh in a packaged build
// (electron-builder extraResources), read from the frontend in a dev run.
const AGENT_LOGO_DIR = app.isPackaged
  ? path.join(process.resourcesPath, 'agents')
  : path.join(__dirname, '..', 'frontend', 'public', 'agents')

// Looked up once a launch: an agent installed while the card is open shows
// as found in the app's own step, which reads the real state.
let cardAgentsCache = null
function cardAgents() {
  if (!cardAgentsCache) {
    cardAgentsCache = listCardAgents({
      platform: process.platform,
      env: process.env,
      home: os.homedir(),
      exists: fs.existsSync,
      logoDir: AGENT_LOGO_DIR,
    })
  }
  return cardAgentsCache
}

// ---------------------------------------------------------------------------
// Engine lifecycle: restart-to-finish-an-update, and uninstall.
//
// Both stop the running server the same way. Quitting the app does NOT stop
// the server (the WSL keepalive / a detached native process outlives the
// window), so "pick up the new engine" and "remove the engine" both have to
// kill the serve process explicitly. Killing the keepalive too is safe: on
// Windows our OWN wsl.exe session (or the next launcher) holds the distro.
const KILL_SERVER =
  "pkill -f 'mindflock serve' 2>/dev/null || true;"
  + " pkill -f 'backend/web/run.py' 2>/dev/null || true;"
  + " pkill -f 'mindflock-wsl-keepalive' 2>/dev/null || true"

// Run a bash script in the engine's environment — inside WSL on Windows (the
// same hidden wscript+base64 transport startServerIfNeeded uses, so no console
// flashes and no quoting has to survive wsl.exe's tokenizer), natively through
// a login shell elsewhere. Fire-and-forget.
function spawnEngineShell(scriptText) {
  if (WIN_NATIVE) {
    // No bash between us and a native engine: the one engine shell anything
    // asks for is KILL_SERVER, which has its own native twin.
    if (scriptText === KILL_SERVER) killNativeServer()
    else console.log('[mindflock] no engine shell on native Windows; skipped')
    return
  }
  try {
    if (WIN_WSL) {
      const b64 = Buffer.from(scriptText, 'utf8').toString('base64')
      const cmd = 'echo ' + b64 + ' | base64 -d | bash'
      const vbs = 'CreateObject("WScript.Shell").Run "wsl.exe ' + WSL_D +
        '-e bash --login -c " & Chr(34) & "' + cmd + '" & Chr(34), 0, False\r\n'
      const vbsPath = path.join(app.getPath('userData'), 'engine-shell.vbs')
      fs.writeFileSync(vbsPath, vbs, 'utf8')
      spawn('wscript.exe', ['//nologo', vbsPath],
        { windowsHide: true, detached: true, stdio: 'ignore' }).unref()
    } else {
      spawn('/bin/bash', ['--login', '-c', scriptText],
        { detached: true, stdio: 'ignore' }).unref()
    }
  } catch (e) {
    console.log('[mindflock] engine shell failed:', e && e.message)
  }
}

// ---------------------------------------------------------------------------
// Signing in to our OWN server. With the access-token gate on (Tailscale mode
// turns it on), the local server answers the window with its sign-in page like
// any other client -- and the token it asks for lives in Settings, behind that
// very page. Restarting can't help. So when the window lands on the sign-in
// page we read the token in the engine's environment (the same trust boundary
// that launched the server) and reload with `?token=`, which the server turns
// into its long-lived cookie and strips from the URL. Deliberately NOT a
// server-side "trust 127.0.0.1" rule: `tailscale serve`, SSH tunnels and other
// reverse proxies all arrive from loopback too.
// Must match <title> in backend/web/core/auth.py:login_page_html
// (tests/unit/test_desktop_auto_sign_in.py pins the pair).
const SIGN_IN_TITLE = 'MindFlock — sign in'
const TOKEN_READ_TIMEOUT_MS = 20000
// A token that already failed to sign us in is not retried for this long, so a
// mismatch (env-pinned token, a second server on the port) leaves the manual
// sign-in form usable instead of reload-looping.
const SIGN_IN_RETRY_MS = 60000
const signInInFlight = new Set()   // windows signing in now
let signInLast = { token: '', at: 0 }

// Bash that prints the local access token. `mindflock token` resolves it
// exactly as the server does (MINDFLOCK_AUTH_TOKEN, MINDFLOCK_SETTINGS_FILE);
// an engine older than that command falls back to the settings file. Mirrors
// the launcher's lookup: dev checkout when MINDFLOCK_REPO is set, else the
// installed CLI on the login PATH or ~/.local/bin.
function tokenScript() {
  const cli = WSL_REPO
    ? 'cd ' + shq(WSL_REPO) + ' && .venv/bin/python -m backend.cli token 2>/dev/null'
    : 'MF="$(command -v mindflock || true)";'
      + ' [ -z "$MF" ] && [ -x "$HOME/.local/bin/mindflock" ] && MF="$HOME/.local/bin/mindflock";'
      + ' [ -n "$MF" ] && "$MF" token 2>/dev/null'
  return '( ' + cli + ' ) || grep -o \'"auth_token": *"[^"]*"\' "$HOME/.mindflock/settings.json"'
    + ' 2>/dev/null | sed \'s/.*"\\([^"]*\\)"$/\\1/\''
}

// The last non-blank line of `out` (a login shell's profile may print above
// it), or '' when it isn't a plausible token.
function lastTokenLine(out) {
  const lines = String(out || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
  const tok = lines.length ? lines[lines.length - 1] : ''
  return /^\S+$/.test(tok) ? tok : ''
}

// Resolve the local server's access token ('' when it can't be read). On
// Windows the script runs inside WSL over the hidden wscript transport, which
// has no stdout -- so the script writes into a file under userData (path
// translated with wslpath) that we read and delete straight away.
function readEngineToken() {
  return new Promise((resolve) => {
    let settled = false
    let child = null
    let outPath = ''
    const finish = (tok) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      if (outPath) { try { fs.unlinkSync(outPath) } catch (e) {} }
      resolve(tok || '')
    }
    const timer = setTimeout(() => {
      try { if (child) child.kill() } catch (e) {}
      finish('')
    }, TOKEN_READ_TIMEOUT_MS)
    try {
      if (WIN_NATIVE) {
        // `mindflock token`, hidden; else the settings file, read directly.
        const fromSettings = () => {
          try {
            const j = JSON.parse(fs.readFileSync(path.join(process.env.HOME || os.homedir(),
              '.mindflock', 'settings.json'), 'utf8'))
            return String((j && (j.auth_token || (j.general && j.general.auth_token))) || '')
          } catch (e) { return '' }
        }
        const spec = eng.nativeTokenCommand({ exe: findNativeEngine(), repo: WIN_REPO })
        if (!spec) return finish(fromSettings())
        let out = ''
        child = spawn(spec.file, spec.args, {
          cwd: spec.cwd, env: eng.nativeServerEnv(process.env, os.homedir()),
          stdio: ['ignore', 'pipe', 'ignore'], windowsHide: true,
        })
        child.stdout.on('data', (d) => { out += d })
        child.on('error', () => finish(fromSettings()))
        child.on('exit', () => finish(lastTokenLine(out) || fromSettings()))
      } else if (WIN_WSL) {
        outPath = path.join(app.getPath('userData'), 'engine-token.out')
        try { fs.unlinkSync(outPath) } catch (e) {}
        const script = 'OUT="$(wslpath -u ' + shq(outPath) + ')"; { ' + tokenScript() + '; } > "$OUT"'
        const b64 = Buffer.from(script, 'utf8').toString('base64')
        const cmd = 'echo ' + b64 + ' | base64 -d | bash'
        const vbs = 'On Error Resume Next\r\n'
          + 'rc = CreateObject("WScript.Shell").Run("wsl.exe ' + WSL_D
          + '-e bash --login -c " & Chr(34) & "' + cmd + '" & Chr(34), 0, True)\r\n'
          + 'WScript.Quit rc\r\n'
        const vbsPath = path.join(app.getPath('userData'), 'read-token.vbs')
        fs.writeFileSync(vbsPath, vbs, 'utf8')
        child = spawn('wscript.exe', ['//nologo', vbsPath], { windowsHide: true, stdio: 'ignore' })
        child.on('error', () => finish(''))
        child.on('exit', () => {
          let out = ''
          try { out = fs.readFileSync(outPath, 'utf8') } catch (e) {}
          finish(lastTokenLine(out))
        })
      } else {
        let out = ''
        child = spawn('/bin/bash', ['--login', '-c', tokenScript()], { stdio: ['ignore', 'pipe', 'ignore'] })
        child.stdout.on('data', (d) => { out += d })
        child.on('error', () => finish(''))
        child.on('exit', () => finish(lastTokenLine(out)))
      }
    } catch (e) {
      finish('')
    }
  })
}

// Called on every load of the app origin: if the server answered with its
// sign-in page, sign the window in with the local token. `w` is the main
// window unless a pop-out asks; `urlFor(extra)` is that window's own page.
async function autoSignIn(w = win, urlFor = appUrl) {
  if (!w || w.isDestroyed() || signInInFlight.has(w)) return
  if (w.webContents.getTitle() !== SIGN_IN_TITLE) return
  signInInFlight.add(w)
  try {
    const tok = await readEngineToken()
    if (!tok) {
      console.log('[mindflock] sign-in page shown; could not read the local access token')
      return
    }
    if (tok === signInLast.token && Date.now() - signInLast.at < SIGN_IN_RETRY_MS) {
      console.log('[mindflock] local access token was refused; leaving the sign-in page to the user')
      return
    }
    signInLast = { token: tok, at: Date.now() }
    if (w.isDestroyed()) return
    console.log('[mindflock] sign-in page shown; signing in with the local access token')
    w.loadURL(urlFor({ token: tok })).catch(() => {})
  } finally {
    signInInFlight.delete(w)
  }
}

// Whether nothing answers on the engine port right now (a refused connect).
function portFree(port) {
  return new Promise((resolve) => {
    let settled = false
    const finish = (free) => { if (!settled) { settled = true; sock.destroy(); resolve(free) } }
    const sock = net.connect({ host: '127.0.0.1', port })
    sock.setTimeout(1500)
    sock.on('connect', () => finish(false))
    sock.on('timeout', () => finish(false))
    sock.on('error', () => finish(true))
  })
}

// How long the old server gets to let go of the port after KILL_SERVER.
const STOP_WAIT_MS = 15000

// Stop the running engine server and WAIT until the port is released — the
// launcher never spawns onto a port that still answers (single-owner rule in
// startServerIfNeeded), so starting before the old process is gone just
// probes, sees it, and does nothing: that is how Settings → Advanced used to
// stick on "Updating…" after a finished engine install. Resolves true once
// the port is free, false if the old server outlived the wait (one more kill
// is sent; the launcher's own probe is the last word).
async function stopEngineServer() {
  spawnEngineShell(KILL_SERVER)
  const deadline = Date.now() + STOP_WAIT_MS
  while (Date.now() < deadline) {
    if (await portFree(PORT)) return true
    await sleep(300)
  }
  console.log('[mindflock] the old server still holds port', PORT, 'after', STOP_WAIT_MS, 'ms')
  spawnEngineShell(KILL_SERVER)
  await sleep(1000)
  return portFree(PORT)
}

// Finish an engine update: stop the old server (and see the port released),
// then let the normal launcher bring a FRESH `mindflock serve` up (resolving
// the shim -> the upgraded venv; a bare re-exec can miss a relocated venv) and
// reconnect the window. Resetting the caches makes the next probe/spawn
// immediate and re-checks the engine version instead of serving the stale
// drift verdict. Resolves once the new server has been asked to start.
async function restartServer() {
  const released = await stopEngineServer()
  lastSpawnAt = 0
  engineNotice = null
  engineSkew = null
  startServerIfNeeded()
  loadApp()
  return released
}

ipcMain.handle('engine:restart', () => { restartServer().catch(() => {}); return { ok: true } })

// The teardown `mindflock uninstall` runs. NO --purge unless the user opts in:
// ~/.mindflock[-assistant] (history + settings) is kept so a reinstall resumes.
// The repo footprint (worktrees, hooks) IS reversed, then the uv tool + shim
// go — matching build/installer.nsh's Windows customUnInstall exactly.
function buildTeardownScript(purge) {
  // export PATH first: a macOS GUI app spawns bash with the minimal launchd
  // PATH, and a bash login shell there doesn't read the user's zsh rc, so
  // ~/.local/bin (where install.sh puts BOTH uv and mindflock) is absent —
  // `command -v uv` then fails and the tool is never removed. Prepending it
  // (exactly as install.sh does) fixes that; the absolute fallbacks below are
  // belt-and-suspenders for an unreadable/empty ~/.local/bin resolution.
  return 'export PATH="$HOME/.local/bin:$PATH";'
    + ' MF="$(command -v mindflock || true)";'
    + ' [ -z "$MF" ] && [ -x "$HOME/.local/bin/mindflock" ] && MF="$HOME/.local/bin/mindflock";'
    + ' UV="$(command -v uv || true)";'
    + ' [ -z "$UV" ] && [ -x "$HOME/.local/bin/uv" ] && UV="$HOME/.local/bin/uv";'
    + ' ' + KILL_SERVER + ';'
    + ' sleep 1;'
    + ' if [ -n "$MF" ]; then MINDFLOCK_NONINTERACTIVE=1 "$MF" uninstall --yes'
    + (purge ? ' --purge' : '') + ' || true; fi;'
    + ' [ -n "$UV" ] && "$UV" tool uninstall mindflock 2>/dev/null || true'
}

// mac / Linux uninstall: no OS hook fires when a .app is trashed or an AppImage
// deleted, so the app does the whole thing — tear down the engine, then remove
// its own shell — and quits. (Windows routes to Add/Remove Programs instead;
// installer.nsh's customUnInstall clears the engine there.)
async function runUninstall(purge) {
  await new Promise((resolve) => {
    try {
      const child = spawn('/bin/bash', ['--login', '-c', buildTeardownScript(purge)],
        { stdio: 'ignore' })
      child.on('exit', resolve)
      child.on('error', resolve)
    } catch (e) { resolve() }
  })
  try {
    if (process.platform === 'darwin') {
      // exe -> MindFlock.app/Contents/MacOS/MindFlock; the bundle is 3 up.
      await shell.trashItem(path.resolve(app.getPath('exe'), '..', '..', '..'))
    } else if (process.env.APPIMAGE) {
      await shell.trashItem(process.env.APPIMAGE)
    }
  } catch (e) {
    console.log('[mindflock] could not remove the app shell:', e && e.message)
  }
  app.exit(0)
}

ipcMain.handle('app:uninstall', async () => {
  if (!win) return { ok: false }
  if (process.platform === 'win32') {
    // Removing the NSIS-installed shell from inside itself isn't possible;
    // Add/Remove Programs is the real path and its customUnInstall clears the
    // engine too. Point the user there rather than doing half the job.
    const r = await dialog.showMessageBox(win, {
      type: 'info',
      title: 'Uninstall MindFlock',
      message: 'Uninstall MindFlock from Windows Settings',
      detail: 'Open Settings → Apps → MindFlock → Uninstall. That removes the app AND '
        + (WIN_WSL ? 'the engine inside WSL' : 'its engine')
        + ' (worktrees, agent hooks, and the mindflock tool) in one '
        + 'step. Your history and settings are kept.',
      buttons: ['Open Apps settings', 'Cancel'],
      defaultId: 0,
      cancelId: 1,
    })
    if (r.response === 0) shell.openExternal('ms-settings:appsfeatures')
    return { ok: true }
  }
  const res = await dialog.showMessageBox(win, {
    type: 'warning',
    title: 'Uninstall MindFlock',
    message: 'Uninstall MindFlock and its engine?',
    detail: 'This stops the server, reverses MindFlock’s changes to your repos (the '
      + 'worktrees and agent hooks it added), and removes the mindflock tool. MindFlock '
      + 'then quits and moves itself to the Trash.',
    checkboxLabel: 'Also delete my history & settings (cannot be undone)',
    checkboxChecked: false,
    buttons: ['Cancel', 'Uninstall'],
    defaultId: 0,
    cancelId: 0,
    noLink: true,
  })
  if (res.response !== 1) return { ok: false }
  await runUninstall(res.checkboxChecked)
  return { ok: true }
})

// Thin dark scrollbars (QtWebEngine/Chromium render fat classic ones otherwise).
const SCROLLBAR_CSS = `
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb {
  background-color: #3a4150; border-radius: 8px;
  border: 2px solid transparent; background-clip: content-box;
}
::-webkit-scrollbar-thumb:hover { background-color: #4b5468; background-clip: content-box; }
::-webkit-scrollbar-corner { background: transparent; }
`

// The window frame is the page's to draw (SPEC §5.1.1): the app's upper bar
// is the title bar, and on Windows/Linux the app draws – □ ✕ at its right end
// (frontend/src/components/WindowControls.tsx), pressing window.winctl. The
// shell no longer lays buttons over the app.
//
// What stays is a fallback for a page that brings no buttons, so a frameless
// window can always be minimized, maximized and closed: the shell's own pages
// (offline.html, the pop-out's waiting and error pages) and an older engine's
// UI. It is hidden by CSS the moment the page has buttons of its own
// (`.mf-winctl-app`), so the app never shows two sets. Same place, size and
// look as the app's: 46 × 38 px each at the top right, 10 px glyphs, Close
// hovering the system's close red. Never on macOS (the system's traffic
// lights). Ids start with "mf-" (loaderror.js leaves them out of the
// server's words).
const FALLBACK_FRAME_CSS = `
#mf-winctl {
  position: fixed; top: 0; right: 0; height: 38px;
  display: flex; -webkit-app-region: no-drag; z-index: 2147483647;
}
body:has(.mf-winctl-app) #mf-winctl { display: none !important; }
#mf-winctl .mf-wbtn {
  -webkit-app-region: no-drag;
  width: 46px; height: 38px; display: grid; place-items: center;
  padding: 0; border: 0; border-radius: 0; background: transparent; cursor: default;
  color: color-mix(in srgb, var(--text, #e4e5e9) 80%, transparent);
}
#mf-winctl .mf-wbtn svg { display: block; fill: none; stroke: currentColor; stroke-width: 1; shape-rendering: crispEdges; pointer-events: none; }
#mf-winctl .mf-wbtn:hover { background: color-mix(in srgb, var(--text, #e4e5e9) 6%, transparent); color: var(--text, #e4e5e9); }
#mf-winctl .mf-wbtn.mf-close:hover { background: #c42b1c; color: #fff; }
`

const FALLBACK_FRAME_JS = `
(function () {
  // macOS draws the real traffic lights (titleBarStyle:'hidden' above), so
  // adding ours would give the window two sets of controls.
  if (${process.platform === 'darwin'}) return;
  if (document.getElementById('mf-winctl') || !document.body || !window.winctl) return;
  var G = {
    min: '<path d="M0 5.5h10"/>',
    max: '<rect x=".5" y=".5" width="9" height="9"/>',
    restore: '<path d="M2.5 2.5V.5h7v7h-2"/><rect x=".5" y="2.5" width="7" height="7"/>',
    close: '<path d="M.5.5l9 9M9.5.5l-9 9"/>'
  };
  function glyph(g) { return '<svg viewBox="0 0 10 10" width="10" height="10" aria-hidden="true">' + G[g] + '</svg>'; }
  var bar = document.createElement('div');
  bar.id = 'mf-winctl';
  bar.setAttribute('role', 'group');
  bar.setAttribute('aria-label', 'Window');
  function mk(cls, g, label, fn) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'mf-wbtn ' + cls;
    b.title = label;
    b.setAttribute('aria-label', label);
    b.innerHTML = glyph(g);
    b.addEventListener('click', function (e) { e.stopPropagation(); try { fn(); } catch (err) {} });
    return b;
  }
  bar.appendChild(mk('mf-min', 'min', 'Minimize', function () { window.winctl.minimize(); }));
  var maxBtn = mk('mf-max', 'max', 'Maximize', function () { window.winctl.toggleMaximize(); });
  bar.appendChild(maxBtn);
  bar.appendChild(mk('mf-close', 'close', 'Close', function () { window.winctl.close(); }));
  document.body.appendChild(bar);
  function setMax(isMax) {
    var label = isMax ? 'Restore' : 'Maximize';
    maxBtn.innerHTML = glyph(isMax ? 'restore' : 'max');
    maxBtn.title = label;
    maxBtn.setAttribute('aria-label', label);
  }
  if (window.winctl.isMaximized) window.winctl.isMaximized().then(setMax, function () {});
  if (window.winctl.onMaximizedChanged) window.winctl.onMaximizedChanged(setMax);
})();
`

// ---------------------------------------------------------------------------
// Update checks. Poll GitHub Releases for a newer MindFlock desktop build and,
// when one exists, nudge the user with a bottom-right toast (injected into the
// loaded page). Entirely best-effort: any network / parse / rate-limit / 404
// (private repo, no releases yet) error is swallowed so an offline machine
// simply never sees a prompt — "only if present and online" falls out of that.
// This is about the desktop app's OWN version; it is unrelated to whether the
// engine has `gh` or GitHub credentials.
// ---------------------------------------------------------------------------
const UPDATE_REPO = process.env.MINDFLOCK_UPDATE_REPO || 'MindFlock/MindFlock'
const UPDATE_RELEASES_URL = 'https://github.com/' + UPDATE_REPO + '/releases/latest'
// Check shortly after launch (once the window has settled), then every 30
// minutes, so a release reaches someone with automatic updates within the
// hour. Checking is not nagging: what the person SEES is decided by the mode
// (upd.offerToast) — in auto mode nothing until it has updated.
const UPDATE_FIRST_DELAY_MS = 20 * 1000
const UPDATE_INTERVAL_MS = 30 * 60 * 1000         // 30 min
// Where "skip this version", the automatic-updates switch and the "what just
// got updated" record are remembered across restarts (and across the swap: an
// app update keeps userData).
const updateStorePath = () => path.join(app.getPath('userData'), 'update-state.json')

let updateAvailable = null   // { version, url, notes } once a newer release is seen
let modeLogged = ''          // the update mode last written to main.log
let skippedVersion = ''      // a version the user asked us to stop nudging about

function readUpdateStore() {
  try { return JSON.parse(fs.readFileSync(updateStorePath(), 'utf8')) || {} }
  catch (e) { return {} }
}
// MERGES `patch` into the stored object (a key set to undefined is dropped):
// the store holds several independent things now, and writing just one of
// them must not wipe the others (Skip used to write `{ skippedVersion }`
// whole).
function writeUpdateStore(patch) {
  const next = Object.assign({}, readUpdateStore(), patch || {})
  try { fs.writeFileSync(updateStorePath(), JSON.stringify(next)) } catch (e) {}
}
// The update mode (auto | ask | off) is ONE setting on the SERVER
// (`updates.mode`), shared by the browser, this app and the CLI. serverUpd is
// the last GET /api/update/check answer (null until one comes back); the mode
// it carries is cached in update-state.json (`mode`) for when the server is
// down. An engine older than that setting answers without `mode`: then the
// shell's own switch (`autoUpdate`, ON unless turned off) decides, exactly as
// before. See upd.resolveMode.
let serverUpd = null
let serverUpdAt = 0
const SERVER_UPD_STALE_MS = 60 * 1000

function updateMode() { return upd.resolveMode(serverUpd, readUpdateStore()) }
// Automatic updates: the mode is auto (with an older engine: the switch is on,
// the default).
function autoUpdateEnabled() { return updateMode() === 'auto' }
// The server drives its own update (a development checkout, an engine this
// shell doesn't manage) and says so: no engine toast here and no engine
// install. An older engine never says so, and then nothing changes.
function serverDrivesEngine() { return !!serverUpd && serverUpd.managed_by_shell === false }
// A server that knows about the mode only announces what the person can act
// on (update.available: mode ask, and installable with one click).
function serverKnowsMode() { return !!serverUpd && upd.MODES.includes(serverUpd.mode) }

// The local access token for the update code's own reads, kept for a few
// minutes: reading it runs a shell (inside WSL on Windows), and the mode is
// read every 30 min and whenever Settings asks.
let tokenCache = { value: '', at: 0 }
async function engineToken() {
  if (tokenCache.value && Date.now() - tokenCache.at < 10 * 60 * 1000) return tokenCache.value
  const value = await readEngineToken().catch(() => '')
  tokenCache = { value, at: value ? Date.now() : 0 }
  return value
}

// Read the server's update view, cache its mode, and make the one-time move of
// the shell's switch onto the server (upd.modeToMigrate). Never throws;
// resolves null when the server didn't answer (the last answer is kept).
let serverUpdInFlight = null
function refreshServerUpdate() {
  if (serverUpdInFlight) return serverUpdInFlight
  serverUpdInFlight = (async () => {
    const token = await engineToken()
    const chk = await fetchLocalJSON('/api/update/check?refresh=0', 8000, token)
    if (!chk || typeof chk !== 'object') return null
    serverUpd = chk
    serverUpdAt = Date.now()
    if (!upd.MODES.includes(chk.mode)) {
      // An older engine: nothing to cache, the shell's switch decides.
      if (readUpdateStore().mode) writeUpdateStore({ mode: undefined })
      return serverUpd
    }
    const store = readUpdateStore()
    // Not from source: a dev shell's store holds no choice anybody made.
    const migrate = SOURCE_RUN ? '' : upd.modeToMigrate(chk, store)
    if (migrate) {
      const res = await postLocalJSON('/api/update/mode', { mode: migrate }, 8000, token)
      if (res && upd.MODES.includes(res.mode)) {
        console.log('[mindflock] update mode set on the server from this app’s switch:', res.mode)
        serverUpd = Object.assign({}, chk, { mode: res.mode, mode_set: true })
        writeUpdateStore({ modeMigrated: true })
      }
    } else if (chk.mode_set === true && !store.modeMigrated) {
      writeUpdateStore({ modeMigrated: true })
    }
    // Cache it. A chosen mode keeps the old switch in step too, so an older
    // engine (a downgrade, a restore) behaves as the person last chose.
    const mode = serverUpd.mode
    writeUpdateStore(serverUpd.mode_set === false ? { mode } : { mode, autoUpdate: mode === 'auto' })
    return serverUpd
  })().catch(() => null).finally(() => { serverUpdInFlight = null })
  return serverUpdInFlight
}

// The server's view, re-read when older than a minute — but never holding a
// caller up longer than `waitMs` (the page asks while it loads).
async function freshServerUpdate(waitMs) {
  if (Date.now() - serverUpdAt < SERVER_UPD_STALE_MS) return serverUpd
  await Promise.race([refreshServerUpdate(), sleep(waitMs || 3000)])
  return serverUpd
}

// Whether the person is shown the offer for an app release `p` / an engine
// notice `n` (upd.offerToast): never when off, always when ask, and in auto
// mode only when it can't install itself or already tried and didn't land.
function offerApp(p) {
  return upd.offerToast({
    mode: updateMode(), version: p.version, tried: autoTried,
    canAuto: !!autoUpdater && appUpd.state !== 'error',
  })
}
function offerEngine(n) {
  return upd.offerToast({ mode: updateMode(), version: n.latest, tried: autoTried, canAuto: true })
}

// Compare dotted numeric versions. >0 if a newer than b, <0 older, 0 equal.
// Lives in electron/update.js (pure, node --test'able) with the skew verdict.
const cmpVersion = upd.cmpVersion

// Resolve the latest release JSON, or null on ANY failure (offline, non-200,
// bad JSON). Never throws.
function fetchLatestRelease() {
  return new Promise((resolve) => {
    let done = false
    const finish = (v) => { if (!done) { done = true; resolve(v) } }
    const req = https.request(
      {
        method: 'GET',
        host: 'api.github.com',
        path: '/repos/' + UPDATE_REPO + '/releases/latest',
        headers: {
          'User-Agent': 'MindFlock-Desktop',
          Accept: 'application/vnd.github+json',
        },
        timeout: 8000,
      },
      (res) => {
        if (res.statusCode !== 200) { res.resume(); return finish(null) }
        let body = ''
        res.setEncoding('utf8')
        res.on('data', (c) => { body += c; if (body.length > 1_000_000) req.destroy() })
        res.on('end', () => { try { finish(JSON.parse(body)) } catch (e) { finish(null) } })
      }
    )
    req.on('error', () => finish(null))               // offline / DNS / TLS -> silent
    req.on('timeout', () => { req.destroy(); finish(null) })
    req.end()
  })
}

// The pending update to show, or null (nothing newer, or the user skipped it).
function pendingUpdate() {
  if (SOURCE_RUN || !updateAvailable) return null
  if (updateAvailable.version === skippedVersion) return null
  return updateAvailable
}

// What the renderer's app-update toast gets: the pending release plus, when
// the engine has run ahead of this app, why the app update matters now.
// null when there is nothing to offer: no release, or the mode says not to
// (off; or auto, which installs it by itself and says so once afterwards).
function updatePayload() {
  const p = pendingUpdate()
  if (!p || !offerApp(p)) return null
  return Object.assign({}, p, {
    auto: appUpd.state,
    skew: engineSkew && engineSkew.appUpdate ? engineSkew.message : '',
  })
}

function pushUpdateToRenderer() {
  const p = updatePayload()
  if (p && win && !win.isDestroyed() && !win.webContents.isDestroyed()) {
    win.webContents.send('update:available', p)
  }
}

async function checkForUpdates() {
  if (SOURCE_RUN) return               // a git checkout: no app toast, no OS notice
  const rel = await fetchLatestRelease()
  if (!rel || !rel.tag_name) return
  const latest = String(rel.tag_name).replace(/^v/i, '').trim()
  if (!latest) return
  if (cmpVersion(latest, app.getVersion()) <= 0) { updateAvailable = null; return }
  updateAvailable = {
    version: latest,
    current: app.getVersion(),
    url: rel.html_url || UPDATE_RELEASES_URL,
    notes: String(rel.name || rel.body || '').slice(0, 280),
  }
  console.log('[mindflock] update available:', latest, '(current', app.getVersion() + ')')
  pushUpdateToRenderer()
  // The in-window toast now announces `latest`; minimized or in the
  // background, an OS notification says so too — once per version, and the
  // page's update.available for the same release adds nothing more.
  // Only what the toast offers (ask mode, or an automatic install that can't
  // happen here): in auto mode the person hears about it once, afterwards.
  const unfocused = win && !win.isDestroyed() && !BrowserWindow.getFocusedWindow()
  if (offerApp(updateAvailable) && claimUpdateNotice(latest) && unfocused) {
    showNotification('MindFlock ' + latest + ' is available', 'Click to open MindFlock and update', 'update')
  }
}

function startUpdateChecks() {
  if (SOURCE_RUN) {
    // No release checks at all: there is nothing a release could do for a
    // checkout. Logged so "why no update toast?" has an answer in main.log.
    console.log('[mindflock] running from source (' + (DEV ? 'dev shell' : 'unpackaged') +
      ') — app update checks off; its server updates a development checkout itself')
    return
  }
  const store = readUpdateStore()
  skippedVersion = store.skippedVersion || ''
  // The relaunch after an update (or the engine-only run's own record): say
  // once what happened. updatedNotice drops a swap that didn't land.
  if (store.updated) {
    updatedNote = upd.updatedNotice(store.updated, app.getVersion())
    writeUpdateStore({ updated: undefined })
    console.log('[mindflock] last update:', updatedNote ? updatedNote.message : 'did not land (' + store.updated.to + ')')
  }
  initAutoUpdater()
  const tick = async () => {
    await refreshServerUpdate()           // the mode (and the one-time move)
    const mode = updateMode()
    if (mode !== modeLogged) {
      modeLogged = mode
      console.log('[mindflock] updates:', mode, serverKnowsMode() ? '(server setting)' : '(this app\u2019s switch)',
        serverDrivesEngine() ? '\u2014 the engine updates itself' : '')
    }
    if (mode === 'off') {
      // Off: no checks and no toasts. Settings' "Check now" still asks.
      updateAvailable = null
      engineNotice = null
      return
    }
    checkForUpdates().catch(() => {})     // a newer release? (drives the toast)
    checkAppUpdate()                      // …and start downloading it
    checkEngineVersion().catch(() => {})  // engine release (offer to update)
  }
  setTimeout(() => { tick().catch(() => {}) }, UPDATE_FIRST_DELAY_MS)
  setInterval(() => { tick().catch(() => {}) }, UPDATE_INTERVAL_MS)
  setInterval(() => { autoUpdateTick().catch(() => {}) }, AUTO_TICK_MS)
}

// ---------------------------------------------------------------------------
// One-click update: the app AND its engine, from one button.
//
// The app half is electron-updater: a newer release is downloaded in the
// background as soon as it is seen (the GitHub release carries latest*.yml +
// blockmaps for it), so the click only has to install. The engine half reuses
// the existing pinned installer (startInstall) — the engine is a separate
// install inside WSL / the user's home that no app installer touches — and is
// skipped for a developer checkout (the engine's own /api/update/check says
// `kind`), so an editable engine is never replaced by a release copy.
//
// Order on click: engine install (small, uv-cached) → stop the old server →
// install the app and relaunch; the relaunched app starts the NEW server. An
// engine-only update (app already current) stops the old server, waits for
// the port to be released, starts the new one and reports its version.
//
// Where the app can't update itself (an unpackaged/dev run, a build whose
// update metadata is missing, or macOS refusing the swap) the button still
// updates the engine and then falls back to the download page.
//
// ONE path: the app toast's Update, the engine toast's Update engine and the
// Settings → Advanced button all call updateEverything({engine, app}) and
// poll the same run state (engineRunState) — there is no second installer
// call site to drift from it. Automatic updates (autoUpdateTick, below) are
// that same call with `auto: true`, made for the person while they're away.
let autoUpdater = null
// state: off | idle | downloading | ready | error
let appUpd = { state: 'off', version: '', percent: 0, error: '' }
// The click's progress, polled by the toast. state: idle | running | failed
let updateRun = { state: 'idle', step: '', message: '' }
// How long a check may stay unanswered ('idle') before the run stops waiting.
const APP_CHECK_SILENT_MS = 90 * 1000
// How long the app may still be running after quitAndInstall before the swap
// counts as failed. Windows/Linux quit within a second or two when it works.
// macOS takes longer: with autoInstallOnAppQuit off, Squirrel.Mac only fetches,
// unpacks and signature-checks the bundle once quitAndInstall is called.
const SWAP_STALL_MS = (process.platform === 'darwin' ? 180 : 30) * 1000
// Set while a quitAndInstall is in flight: { engineUpdated }.
let swapPending = null

function initAutoUpdater() {
  if (!app.isPackaged || DEV || process.env.MINDFLOCK_DISABLE_AUTOUPDATE === '1') return
  try {
    autoUpdater = require('electron-updater').autoUpdater
  } catch (e) {
    console.log('[mindflock] auto-update unavailable:', e && e.message)
    return
  }
  autoUpdater.autoDownload = true
  // Never swap the app on a plain quit: the engine has to move with it (and
  // first), which only updateEverything does — the button, or the automatic
  // run while the person is away (autoUpdateTick). Quitting stays instant.
  autoUpdater.autoInstallOnAppQuit = false
  autoUpdater.logger = {
    info: (m) => console.log('[updater]', m),
    warn: (m) => console.log('[updater] warn:', m),
    error: (m) => console.log('[updater] error:', m),
    debug: () => {},
  }
  // MINDFLOCK_UPDATE_FEED points the updater at a plain directory holding a
  // latest*.yml + the build it names (a staging feed, or a local end-to-end
  // test); unset = the GitHub releases this build was published from.
  if (process.env.MINDFLOCK_UPDATE_FEED) {
    autoUpdater.setFeedURL({ provider: 'generic', url: process.env.MINDFLOCK_UPDATE_FEED })
  }
  appUpd = { state: 'idle', version: '', percent: 0, error: '' }
  autoUpdater.on('update-available', (info) => {
    appUpd = { state: 'downloading', version: String(info && info.version || ''), percent: 0, error: '' }
    pushUpdateToRenderer()
  })
  autoUpdater.on('update-not-available', () => {
    if (appUpd.state !== 'ready') appUpd = { state: 'idle', version: '', percent: 0, error: '' }
  })
  autoUpdater.on('download-progress', (p) => {
    appUpd.state = 'downloading'
    appUpd.percent = Math.max(0, Math.min(100, Math.round((p && p.percent) || 0)))
  })
  autoUpdater.on('update-downloaded', (info) => {
    appUpd = { state: 'ready', version: String(info && info.version || appUpd.version), percent: 100, error: '' }
    console.log('[mindflock] app update', appUpd.version, 'downloaded — ready to install')
    pushUpdateToRenderer()
    // Unattended end-to-end tests only: press the button for them.
    if (process.env.MINDFLOCK_UPDATE_AUTOINSTALL === '1') updateEverything()
  })
  autoUpdater.on('error', (err) => {
    appUpd = { state: 'error', version: appUpd.version, percent: 0, error: String(err && err.message || err).slice(0, 300) }
    console.log('[mindflock] app auto-update failed — falling back to the download page:', appUpd.error)
    pushUpdateToRenderer()
    // The swap itself failed (macOS: Squirrel refusing the signature, which
    // it only checks now; Linux: the AppImage couldn't be replaced): say so
    // now instead of at the stall timeout.
    if (swapPending) setTimeout(() => { swapStalled().catch(() => {}) }, 1000)
  })
}

function checkAppUpdate() {
  if (!autoUpdater || appUpd.state === 'downloading' || appUpd.state === 'ready') return
  // The 'error' event carries the reason. The background download is a promise
  // of its own (autoDownload): caught here too, or every failed download
  // (offline, cut off, a checksum mismatch) lands in main.log as a FATAL
  // unhandledRejection. electron/test/update_sim.test.js.
  autoUpdater.checkForUpdates()
    .then((r) => { if (r && r.downloadPromise) r.downloadPromise.catch(() => {}) })
    .catch(() => {})
}

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)) }

// Should the click update the engine, and to what? Only a RELEASE install
// (uv tool) is touched: a developer's checkout (MINDFLOCK_REPO, or the engine
// reporting `editable`) and anything we can't identify are left alone.
async function enginePlan(target) {
  if (WSL_REPO) return { needed: false, dev: true, why: 'developer checkout (MINDFLOCK_REPO)' }
  const current = await localEngineVersion()
  if (!current || !target) return { needed: false, why: 'engine version unknown' }
  if (cmpVersion(target, current) < 0) {
    // Never the state.json downgrade path: a newer engine stays.
    return { needed: false, why: 'engine ' + current + ' is newer than ' + target + ' — not downgraded' }
  }
  if (cmpVersion(target, current) === 0) return { needed: false, why: 'engine already ' + current }
  const token = await readEngineToken().catch(() => '')
  const chk = await fetchLocalJSON('/api/update/check', 8000, token)
  const kind = chk && chk.kind
  // The server drives its own update (a development checkout under this
  // window, an engine this app doesn't manage): installing here as well
  // would be a second update racing the first.
  if (chk && chk.managed_by_shell === false) {
    return { needed: false, selfManaged: true, why: 'the engine updates itself' }
  }
  // install.sh (pinned) reinstalls a uv-tool OR a pipx engine the way it was
  // installed (install.json); an editable checkout or an unknown install is
  // left alone.
  if (kind && kind !== 'uv-tool' && kind !== 'pipx') {
    return { needed: false, dev: kind === 'editable', why: 'engine is a ' + kind + ' install — update it yourself' }
  }
  if (!kind) return { needed: false, why: "couldn't confirm the engine is a release install" }
  return { needed: true, current, ref: 'v' + target }
}

// The engine's version once the restarted server answers with `target` (or
// anything, with no target), '' when it hasn't within `timeoutMs`.
async function waitForEngine(target, timeoutMs) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    const v = await localEngineVersion()
    if (v && (!target || cmpVersion(v, target) >= 0)) return v
    await sleep(1000)
  }
  return ''
}

// `opts.engine` / `opts.app` (default both): which halves this click may
// touch. Each half still only runs when it is actually behind.
async function updateEverything(opts) {
  const want = Object.assign({ engine: true, app: true, auto: false }, opts || {})
  if (updateRun.state === 'running') return updateRun
  if (SOURCE_RUN) {
    // No button reaches here from a source run (nothing offers one), but a
    // stale page could still call it: never install a release over a checkout.
    updateRun = { state: 'idle', step: 'manual', message: 'Running from source \u2014 this app doesn\u2019t update itself.' }
    return updateRun
  }
  updateRun = { state: 'running', step: 'engine', message: 'Checking the engine…' }
  try {
    const target = (appUpd.version || (updateAvailable && updateAvailable.version)
      || (engineNotice && engineNotice.latest) || '')
    const plan = want.engine
      ? await enginePlan(target)
      : { needed: false, why: 'engine step not requested' }
    let engineUpdated = false
    if (plan.needed) {
      updateRun.message = 'Updating the engine to ' + target + '…'
      const res = await installEngineForUpdate(plan.ref)
      if (!res.ok) {
        updateRun = { state: 'failed', step: 'engine', message: res.message }
        return updateRun
      }
      engineUpdated = true
    } else {
      console.log('[mindflock] engine step skipped:', plan.why)
      // A developer's engine: nothing here will ever update it, so stop
      // offering to (the engine toast, Settings, the automatic run).
      if (plan.dev) { engineNotice = null; engineIsDev = true }
      if (plan.selfManaged) engineNotice = null
    }

    const appNewer = want.app && (
      (updateAvailable && cmpVersion(updateAvailable.version, app.getVersion()) > 0)
      || (appUpd.version && cmpVersion(appUpd.version, app.getVersion()) > 0))
    // A download that failed earlier (offline, cut off, the release's assets
    // still uploading) gets one fresh try on this click before the run falls
    // back to the download page. A real "can't swap here" (macOS refusing the
    // signature) just fails again and falls back as before.
    if (appNewer && autoUpdater && appUpd.state === 'error' && !want.auto) {
      console.log('[mindflock] retrying the app download that failed:', appUpd.error)
      appUpd = { state: 'idle', version: appUpd.version, percent: 0, error: '' }
    }
    if (appNewer && autoUpdater && (appUpd.state === 'downloading' || appUpd.state === 'idle')) {
      if (appUpd.state === 'idle') checkAppUpdate()
      updateRun.step = 'download'
      const deadline = Date.now() + 20 * 60 * 1000
      // 'idle' that never moves: the updater answered nothing at all (a Linux
      // build not run as an AppImage — no APPIMAGE — is silent). Don't sit
      // out the 20-minute download deadline for an event that isn't coming.
      const idleDeadline = Date.now() + APP_CHECK_SILENT_MS
      while ((appUpd.state === 'downloading' || appUpd.state === 'idle') && Date.now() < deadline) {
        if (appUpd.state === 'idle' && Date.now() > idleDeadline) {
          appUpd = Object.assign({}, appUpd, { state: 'error', error: 'the app updater did not answer' })
          break
        }
        updateRun.message = 'Downloading MindFlock ' + (appUpd.version || target)
          + (appUpd.percent ? ' — ' + appUpd.percent + '%' : '') + '…'
        await sleep(1000)
      }
    }
    if (appNewer && appUpd.state === 'ready') {
      updateRun = { state: 'running', step: 'restart', message: 'Restarting into MindFlock ' + appUpd.version + '…' }
      // Stop the old engine server first (and see the port released): quitting
      // the app leaves it running, and the relaunched app should bring up the
      // engine just installed.
      if (engineUpdated) await stopEngineServer()
      else await sleep(300)
      // The relaunched app reads this back and says once what happened.
      writeUpdateStore({ updated: { kind: 'app', to: appUpd.version, from: app.getVersion(), auto: !!want.auto } })
      // The Linux AppImage updater starts the NEW app before this one quits;
      // holding the single-instance lock then makes the new one hand its argv
      // to us and exit, and we quit too — nothing left running. Let go of it
      // (harmless on Windows/macOS, whose installer starts the app after we
      // are gone); swapStalled takes it back if we don't quit after all.
      try { app.releaseSingleInstanceLock() } catch (e) {}
      swapPending = { engineUpdated }
      const stalled = setTimeout(() => { swapStalled().catch(() => {}) }, SWAP_STALL_MS)
      if (stalled.unref) stalled.unref()
      autoUpdater.quitAndInstall(true, true)   // silent install, relaunch after
      return updateRun
    }
    if (appNewer) {
      // The app can't swap itself here — finish the engine, then the page.
      // Never a browser tab nobody asked for: an automatic run only starts
      // with the download 'ready' (upd.autoUpdateVerdict), so landing here
      // means the swap fell through — leave the page to the toast's button.
      if (engineUpdated) await restartServer()
      if (want.auto) {
        updateRun = { state: 'idle', step: 'manual', message: 'The app update couldn\u2019t install itself \u2014 use the Update button.' }
        return updateRun
      }
      shell.openExternal(upd.safeDownloadUrl(updateAvailable && updateAvailable.url, UPDATE_RELEASES_URL)).catch(() => {})
      updateRun = {
        state: 'idle', step: 'manual',
        message: (engineUpdated ? 'Engine updated. ' : '')
          + 'This app can\u2019t update itself here — install the download that just opened.'
          + (appUpd.error ? ' (' + appUpd.error + ')' : ''),
      }
      return updateRun
    }
    // Engine-only: the app is current. Stop the old server, start the new
    // one once the port is free, and report the version it answers with —
    // the run is not "done" until the new engine is up.
    if (engineUpdated) {
      updateRun = { state: 'running', step: 'restart', message: 'Restarting the engine…' }
      await restartServer()
      const v = await waitForEngine(target, 90 * 1000)
      if (v) setUpdatedNote(upd.updatedNotice({ kind: 'engine', to: v, auto: !!want.auto }, app.getVersion()))
      updateRun = v
        ? { state: 'idle', step: 'done', message: 'Engine ' + v + ' is running.' }
        : {
            state: 'failed', step: 'restart',
            message: 'The engine was installed, but the server didn\u2019t come back within 90 s \u2014 check Settings \u2192 System logs.',
          }
    } else {
      updateRun = { state: 'idle', step: 'done', message: 'Already up to date (' + plan.why + ').' }
    }
    return updateRun
  } catch (e) {
    updateRun = { state: 'failed', step: updateRun.step, message: 'Update failed: ' + (e && e.message) }
    return updateRun
  }
}

// quitAndInstall was called but this app is still running: the updater said
// 'error', or SWAP_STALL_MS went by. electron-updater reports a failed install
// on its 'error' event and simply doesn't quit (the AppImage couldn't be
// replaced, the installer couldn't start, Squirrel.Mac refused the signature);
// a vetoed quit says nothing at all. Without this the run stayed "Restarting
// into MindFlock X…" for good, which also blocked every later automatic run,
// and the engine server stopped for the swap stayed down.
async function swapStalled() {
  const pending = swapPending
  swapPending = null
  if (!pending || updateRun.state !== 'running' || updateRun.step !== 'restart') return
  const engineUpdated = pending.engineUpdated
  console.log('[mindflock] the app update did not install itself (still running',
    'or reported an error)', appUpd.error ? '— ' + appUpd.error : '')
  try { app.requestSingleInstanceLock() } catch (e) {}
  writeUpdateStore({ updated: undefined })
  if (appUpd.state !== 'error') {
    appUpd = Object.assign({}, appUpd, { state: 'error', error: appUpd.error || 'the install did not start' })
  }
  // The old server was stopped for the swap: bring the (new) engine back.
  if (engineUpdated && await portFree(PORT)) await restartServer()
  updateRun = {
    state: 'failed', step: 'restart',
    message: 'MindFlock ' + (appUpd.version || '') + ' downloaded but couldn’t install itself'
      + (appUpd.error ? ' (' + appUpd.error + ')' : '') + '. Retry, or install it from the download page.',
  }
  pushUpdateToRenderer()
}

// The engine install of an update run, and how it ended: { ok } or
// { ok: false, message }. On native Windows a failure is checked against the
// engine itself. install.ps1 builds the new engine beside the old one and
// puts the old one back if the swap fails, so normally the engine is intact
// and only the server (stopped for the swap) needs starting again. But an
// engine that no longer runs — an older installer, a crash mid-swap, the
// 2026-11-13 in-place rebuild — must never be left serving from memory until
// its next import fails: the server is stopped, the install runs once more
// with it down, and if that doesn't bring the engine back the offline page
// says so and offers the repair (engine-broken).
async function installEngineForUpdate(ref) {
  startInstall(ref)
  while (install.state === 'running') await sleep(1000)
  if (install.state === 'done') return { ok: true }
  const code = install.code
  if (!WIN_NATIVE) {
    // The bundled install.sh builds the new engine beside the old one first
    // and puts the old one back if the swap fails (its "stage" step), so a
    // failure leaves the engine as it was; the server was never stopped.
    return {
      ok: false,
      message: 'The engine update failed (exit ' + code + '). Your engine was left as it was and keeps running — retry later.',
    }
  }
  let why = await probeNativeEngine(60000)
  if (!why) {
    // Stopped for the swap (MINDFLOCK_INSTALL_STOP_SERVER) — or still up,
    // when the build failed before it: then there is nothing to restart.
    if (await portFree(PORT)) await restartServer()
    return {
      ok: false,
      message: 'The engine update failed (exit ' + code + '). Your engine was left as it was and is running again — retry later.',
    }
  }
  console.log('[mindflock] the engine no longer runs after a failed update (' + why
    + ') — stopping the server and installing again')
  await stopEngineServer()
  updateRun.message = 'The engine update failed and left the engine broken — repairing it…'
  startInstall(ref)
  while (install.state === 'running') await sleep(1000)
  why = await probeNativeEngine(60000)
  if (!why && install.state === 'done') {
    console.log('[mindflock] engine repaired on the second install')
    return { ok: true }
  }
  if (!why) {
    await restartServer()
    return {
      ok: false,
      message: 'The engine update failed (exit ' + install.code + '). Your engine runs again on its previous version — retry later.',
    }
  }
  engineBroken = why
  setDiag('engine-broken', why)
  console.log('[mindflock] the engine is still broken after a repair attempt:', why)
  if (win && !win.isDestroyed()) showOffline(true)
  return {
    ok: false,
    message: 'The engine update failed and MindFlock’s engine no longer runs (' + why
      + '). Use “Repair the engine” on the page MindFlock is showing.',
  }
}

// Renderer bridge (see preload's `mfupdate`). `get` lets a freshly-loaded page
// pull the current state even if the push fired before its listener existed.
// It also carries the update mode (auto | ask | off), whether or not there is
// anything to offer.
ipcMain.handle('update:get', async () => {
  await freshServerUpdate(3000)
  return Object.assign({ mode: updateMode() }, updatePayload() || {})
})
ipcMain.handle('update:install', () => updateEverything({ engine: true, app: true }))
ipcMain.handle('update:state', () => ({ app: appUpd, run: updateRun }))
ipcMain.on('update:open', (_e, url) => {
  // Any page in the window can call this: only a web page is opened, never a
  // file:// path or another app's URL scheme (shell.openExternal runs those).
  shell.openExternal(upd.safeDownloadUrl(url, UPDATE_RELEASES_URL)).catch(() => {})
})
ipcMain.on('update:skip', (_e, version) => {
  skippedVersion = String(version || (updateAvailable && updateAvailable.version) || '')
  writeUpdateStore({ skippedVersion })
})
// Settings → Advanced's "Install updates automatically" switch. The mode
// lives on the server now, so the switch is carried there too (on -> auto;
// off -> ask when it was auto, an explicit off stays off: upd.modeForSwitch).
// An older engine has no mode: the stored switch is all there is, as before.
ipcMain.handle('update:set-auto', async (_e, on) => {
  writeUpdateStore({ autoUpdate: !!on })
  console.log('[mindflock] automatic updates', on ? 'on' : 'off')
  autoVerdictLogged = ''               // the next tick logs its verdict afresh
  const srv = await refreshServerUpdate()
  if (srv && upd.MODES.includes(srv.mode)) {
    const want = upd.modeForSwitch(!!on, srv.mode)
    if (want !== srv.mode) {
      const res = await postLocalJSON('/api/update/mode', { mode: want }, 8000, await engineToken())
      if (res && upd.MODES.includes(res.mode)) {
        serverUpd = Object.assign({}, serverUpd, { mode: res.mode, mode_set: true })
        writeUpdateStore({ mode: res.mode, autoUpdate: res.mode === 'auto', modeMigrated: true })
      } else {
        console.log('[mindflock] could not set the update mode on the server')
      }
    }
  }
  // Turned off (ask): what was waiting to install itself is offered instead.
  pushUpdateToRenderer()
  pushEngineNotice()
  return { autoUpdate: autoUpdateEnabled(), mode: updateMode() }
})
// The "Updated to X" note, taken ONCE: the page that shows it consumes it.
ipcMain.handle('update:done', () => { const n = updatedNote; updatedNote = null; return n })

// ---------------------------------------------------------------------------
// Automatic updates: the same updateEverything() the button runs, started by
// the shell itself when it can't interrupt anyone.
//
// Why "when away", and not "on quit": electron-updater's autoInstallOnAppQuit
// stays false (see initAutoUpdater) because the engine has to move WITH the
// app, before it — an engine install is a multi-second-to-minutes shell run
// inside WSL/the user's home that a quitting app can't reliably wait for, and
// quitting the app must stay instant. Installing at an arbitrary moment isn't
// acceptable either: the swap relaunches the window, and the engine restart
// drops every open terminal stream for a few seconds.
//
// So once a minute autoUpdateTick asks upd.autoUpdateVerdict (pure, pinned in
// electron/test/update.test.js) whether to go now: something is ready (the
// app release fully downloaded, or — app current — an engine behind the
// newest release); not skipped, not off, not a source run; the person has
// been away ≥ 10 min (system idle, or the screen locked; for an engine-only
// update a minimized/hidden window counts too, since nothing relaunches);
// and no agent turn on this machine is 'working' — waiting at most 2 h for
// that, so an overnight loop can't hold every update off forever. Each
// version is attempted at most once per run of the app; a failed run leaves
// the toast and Settings → Advanced to the person. After it lands, the next
// page load says "Updated to MindFlock X." once (updatedNote).
const AUTO_TICK_MS = 60 * 1000
let updatedNote = null       // { version, auto, message } until a page takes it
let autoTried = []           // versions auto-attempted this run of the app
let autoWaitSince = 0        // when 'working' sessions first held off an update
let autoHiddenSince = 0      // when the window was first seen minimized/hidden
let autoVerdictLogged = ''   // last verdict logged (log changes, not every minute)
let autoTicking = false

function setUpdatedNote(n) {
  updatedNote = n
  if (!n) return
  console.log('[mindflock]', n.message)
  // The page already loaded (the engine-only run reloads it before the new
  // server answers): tell it there's a note to take. A page that isn't the
  // app ignores this and the next app load takes it instead.
  if (win && !win.isDestroyed() && !win.webContents.isDestroyed()) win.webContents.send('update:done-ready')
}

// What the person is doing, from the OS: seconds since the last input
// anywhere, and whether the screen is locked. powerMonitor is main-process
// only and needs app 'ready' (the tick starts after it). Some Linux sessions
// (Wayland without the idle protocol) always report 0 — never "away", which
// is the safe failure: the toast still offers the update.
function systemIdle() {
  try {
    const idleSec = powerMonitor.getSystemIdleTime()
    const locked = powerMonitor.getSystemIdleState(upd.AUTO_IDLE_SEC) === 'locked'
    return { idleSec, locked }
  } catch (e) { return { idleSec: 0, locked: false } }
}

// This machine's sessions with an agent turn running, or null (server down,
// or the token-gated read refused). Only asked once everything else says go.
async function workingSessions() {
  const token = await readEngineToken().catch(() => '')
  return upd.workingCount(await fetchLocalJSON('/api/instances', 8000, token))
}

// No MindFlock window in sight: the main one and every pop-out minimized or
// hidden. A person working in a pop-out while the main window is minimized
// is still here, and an automatic restart would close that window on them.
function appHidden() {
  if (!win || win.isDestroyed()) return false
  return BrowserWindow.getAllWindows().every((w) => w.isDestroyed() || w.isMinimized() || !w.isVisible())
}

async function autoUpdateTick() {
  if (autoTicking || SOURCE_RUN) return
  autoTicking = true
  try {
    const now = Date.now()
    const hidden = appHidden()
    autoHiddenSince = hidden ? (autoHiddenSince || now) : 0
    const st = Object.assign({
      source: SOURCE_RUN,
      enabled: autoUpdateEnabled(),
      running: updateRun.state === 'running' || install.state === 'running',
      appCurrent: app.getVersion(),
      appState: appUpd.state,
      appVersion: appUpd.version,
      release: updateAvailable ? updateAvailable.version : '',
      engineCurrent: engineNotice ? engineNotice.current : '',
      engineLatest: engineNotice ? engineNotice.latest : '',
      skipped: skippedVersion,
      tried: autoTried,
      hiddenSec: autoHiddenSince ? (now - autoHiddenSince) / 1000 : 0,
      working: 0,
      waitedMs: autoWaitSince ? now - autoWaitSince : 0,
      // Native Windows: a working turn holds the engine swap off for good
      // (upd.autoUpdateVerdict, rule 7).
      holdWhileWorking: WIN_NATIVE,
    }, systemIdle())
    let v = upd.autoUpdateVerdict(st)
    // Everything else says go: only now pay for a fresh look at the mode
    // (another device or `mindflock update --auto` may have changed it)...
    if (v.go) st.enabled = (await freshServerUpdate(10000), autoUpdateEnabled())
    // ...and for the sessions read.
    if (v.go) v = upd.autoUpdateVerdict(Object.assign(st, { working: await workingSessions() }))
    autoWaitSince = v.wait ? (autoWaitSince || now) : 0
    const line = v.why + (v.version ? ' (' + v.kind + ' ' + v.version + ')' : '')
    if (line !== autoVerdictLogged) {
      autoVerdictLogged = line
      console.log('[mindflock] auto-update:', v.go ? 'installing now —' : 'not now —', line)
    }
    if (!v.go) return
    autoTried.push(v.version)
    const run = await updateEverything({ engine: true, app: v.kind === 'app', auto: true })
    console.log('[mindflock] auto-update finished:', run.state, run.step, run.message)
    // Didn't land (failed, or the app can't swap itself here): it is now the
    // person's to do, so the toast offers it (upd.offerToast: already tried).
    if (run.state !== 'running') { pushUpdateToRenderer(); pushEngineNotice() }
  } finally {
    autoTicking = false
  }
}

// ---------------------------------------------------------------------------
// Engine / app version drift.
//
// The shell pins the engine to its own version at install time (INSTALL_REF),
// but it only ever RUNS that install when the engine is ABSENT -- the offline
// page's 'not-installed' state. So updating the app alone leaves the old
// engine in place indefinitely, and `curl install.sh | sh` (which defaults to
// main) can push the engine AHEAD of the app instead. Nothing checked either
// direction, and the engine-ahead case can trip the backend's state.json
// downgrade path, where the session list comes up empty until the versions
// line up again.
//
// The engine reports its version through GET /api/doctor, which every client
// already talks to -- so one HTTP code path covers macOS, Linux and
// Windows/WSL identically (no wsl.exe transport, no stdout parsing).
// Engine-update state: set when the INSTALLED engine is older than the latest
// RELEASED engine. Release-anchored (not app-anchored): the engine tracks the
// latest release independently of whether the desktop shell was updated, so an
// engine-only version bump still reaches a user who hasn't taken the app
// update yet (the shell updates itself too — electron-updater, same signed
// identity on macOS — but only when its button is pressed). null = up to date
// / unknown.
let engineNotice = null      // { current, latest, ref } | null
// Version-skew state: the engine has run AHEAD of this app (install.sh re-run
// by hand, `mindflock update` with the app behind). See upd.skewNotice: with
// an app release out the app toast says so; otherwise a one-line notice. The
// engine is never downgraded to match.
let engineSkew = null        // { kind: 'skew', engine, app, appUpdate, message } | null
// What the last check actually learned, so Settings can tell "up to date"
// apart from "couldn't tell" (which it used to report as up to date).
let engineCheck = { checked: false, current: '' }
// The engine is a developer checkout (enginePlan's `dev`): true / false once
// known, null until then. See checkEngineVersion.
let engineIsDev = null

// GET a JSON document from the local server, or null on ANY failure. Never
// throws: an engine check must never be able to break app startup.
// `opts.status`: resolve { status, json } instead (status 0 when nothing
// answered; json null unless a 200 parsed) — the presence poll (tray.js) tells
// a refused read (the access-token gate: read the token, try again) from a
// server that is down. `opts.maxBytes`: a larger cap than 1 MB (the session
// list outgrows it with many rows).
function fetchLocalJSON(pathname, timeoutMs, token, opts) {
  const o = opts || {}
  const cap = o.maxBytes || 1_000_000
  return new Promise((resolve) => {
    let done = false
    const finish = (status, json) => {
      if (done) return
      done = true
      resolve(o.status ? { status, json } : json)
    }
    let req
    try {
      req = http.get(
        {
          host: '127.0.0.1', port: PORT, path: pathname, timeout: timeoutMs || 4000,
          // X-MindFlock-Shell: this desktop app's version. The engine reports
          // it in its hello (shell_version), so "Update all my devices" on
          // another machine can say this app updates on its next launch.
          headers: Object.assign(
            { 'X-MindFlock-Shell': app.getVersion() },
            token ? { Authorization: 'Bearer ' + token } : {}
          ),
        },
        (res) => {
          if (res.statusCode !== 200) { res.resume(); return finish(res.statusCode, null) }
          let body = ''
          res.setEncoding('utf8')
          res.on('data', (c) => { body += c; if (body.length > cap) req.destroy() })
          res.on('end', () => { try { finish(200, JSON.parse(body)) } catch (e) { finish(0, null) } })
        }
      )
    } catch (e) { return finish(0, null) }
    req.on('error', () => finish(0, null))
    req.on('timeout', () => { req.destroy(); finish(0, null) })
  })
}

// POST a JSON body to the local server and resolve its JSON answer, or null on
// ANY failure (not 200, offline, bad JSON). Never throws. The same port,
// token and shell header as fetchLocalJSON.
function postLocalJSON(pathname, body, timeoutMs, token) {
  return new Promise((resolve) => {
    let done = false
    const finish = (v) => { if (!done) { done = true; resolve(v) } }
    const data = JSON.stringify(body || {})
    let req
    try {
      req = http.request(
        {
          method: 'POST', host: '127.0.0.1', port: PORT, path: pathname, timeout: timeoutMs || 4000,
          headers: Object.assign(
            {
              'Content-Type': 'application/json',
              'Content-Length': Buffer.byteLength(data),
              'X-MindFlock-Shell': app.getVersion(),
            },
            token ? { Authorization: 'Bearer ' + token } : {}
          ),
        },
        (res) => {
          if (res.statusCode !== 200) { res.resume(); return finish(null) }
          let out = ''
          res.setEncoding('utf8')
          res.on('data', (c) => { out += c; if (out.length > 1_000_000) req.destroy() })
          res.on('end', () => { try { finish(JSON.parse(out)) } catch (e) { finish(null) } })
        }
      )
    } catch (e) { return finish(null) }
    req.on('error', () => finish(null))
    req.on('timeout', () => { req.destroy(); finish(null) })
    req.end(data)
  })
}

// The running engine's version ('' when it can't be read).
async function localEngineVersion() {
  for (const p of ['/api/remote/hello', '/api/doctor']) {
    const doc = await fetchLocalJSON(p)
    const v = doc && typeof doc.version === 'string' ? doc.version.trim() : ''
    if (v) return v
  }
  return ''
}

async function checkEngineVersion() {
  // Compare the INSTALLED engine (GET /api/doctor) against the latest RELEASED
  // engine (GitHub /releases/latest). Re-runnable (no one-shot latch): a new
  // release can drop mid-session, and a re-check after an update clears the
  // notice. Every failure path is silent — an engine check must never break
  // startup, and "offline / no release / server booting" simply tries later.
  if (SOURCE_RUN) return               // dev: Electron's own version is noise
  // The PUBLIC identity ping first: with the access-token gate on (Tailscale
  // mode) /api/doctor 401s this tokenless request, and every check silently
  // ended in "up to date". /api/doctor stays as the fallback for engines that
  // predate the ping.
  const current = await localEngineVersion()
  if (!current) {                      // server down / booting -- try later
    engineCheck = { checked: false, current: '' }
    return
  }
  const rel = await fetchLatestRelease()
  const latest = rel && rel.tag_name ? String(rel.tag_name).replace(/^v/i, '').trim() : ''
  engineCheck = { checked: !!latest, current }
  // Engine newer than the app? Say so (never silently), and never downgrade.
  const skew = upd.skewNotice(current, app.getVersion(), latest, skippedVersion)
  const skewChanged = JSON.stringify(skew) !== JSON.stringify(engineSkew)
  engineSkew = skew
  if (skew) {
    console.log('[mindflock] engine', current, 'is newer than this app', app.getVersion(),
      skew.appUpdate ? '— an app update is out' : '— no app update available')
    engineNotice = null                // an older engine is not the problem here
    if (skew.appUpdate) { pushUpdateToRenderer(); return }
    // No app release to fix it with: nothing the person can do, so it is
    // logged (above) and shown in Settings, never toasted.
    if (skewChanged) console.log('[mindflock] the app catches up with the engine at its next release')
    // No app update to offer (none out, or the person skipped it): the engine
    // can still be behind the newest release — fall through so that toast is
    // not lost behind the skew note.
  }
  if (!latest || cmpVersion(latest, current) <= 0) {
    engineNotice = null                // up to date (or couldn't tell) — no nag
    return
  }
  // A developer's engine (MINDFLOCK_REPO, or an editable install) is never
  // offered an update nothing here can do — the button would only say
  // "update it yourself". Asked once per run of the app (enginePlan reads
  // /api/update/check with the token), and only once an update exists.
  // The server drives its own update (it said so: managed_by_shell false):
  // no engine toast here, it installs by itself or offers it in its own page.
  if (serverDrivesEngine()) {
    engineNotice = null
    console.log('[mindflock] engine', current, '< release', latest, '\u2014 the engine updates itself')
    return
  }
  if (engineIsDev == null) {
    const plan = await enginePlan(latest)
    if (plan.dev) engineIsDev = true
    else if (plan.needed) engineIsDev = false
  }
  if (engineIsDev) {
    engineNotice = null
    console.log('[mindflock] engine', current, '< release', latest, '— a developer checkout, not offered')
    return
  }
  engineNotice = { current, latest, ref: 'v' + latest }
  console.log('[mindflock] engine update available:', current, '->', latest)
  pushEngineNotice()
}

function pushEngineNotice() {
  // With an app update pending, its one "Update" button updates the engine too
  // (see updateEverything) — a second toast would be two buttons for one job.
  if (pendingUpdate()) return
  // Only an engine behind the newest release, and only when the mode says to
  // offer it (off: never; auto: when it installs by itself, afterwards).
  const notice = engineNotice && offerEngine(engineNotice) ? engineNotice : null
  if (notice && win && !win.isDestroyed() && !win.webContents.isDestroyed()) {
    win.webContents.send('engine:notice', notice)
  }
}

ipcMain.handle('engine:get', () =>
  (pendingUpdate() || !engineNotice || !offerEngine(engineNotice) ? null : engineNotice))
// What Settings → Advanced polls to show/hide its engine-update control.
// `checked` is false when the last check couldn't read the engine's version
// or the latest release (offline, server booting) -- not "up to date".
//
// A failed last check is run again before answering (bounded: the local
// probe and the GitHub read each time out), so Settings' "Check again" really
// checks instead of re-reading the same failure until the next 30-minute tick.
ipcMain.handle('engine:update-info', async () => {
  await freshServerUpdate(3000)
  if (!SOURCE_RUN && !engineNotice && !engineCheck.checked) {
    try { await checkEngineVersion() } catch (e) { /* stays "couldn't check" */ }
  }
  return engineUpdateInfo()
})
function engineUpdateInfo() {
  return Object.assign(
    engineNotice
      ? { available: true, checked: true, current: engineNotice.current, latest: engineNotice.latest }
      : { available: false, checked: engineCheck.checked, current: engineCheck.current },
    // The app-update toast is the one button when the app is behind too.
    { appUpdate: !!pendingUpdate(), skew: engineSkew ? engineSkew.message : '' },
    // A run from source: Settings says "update with git" instead of a button.
    // Otherwise the automatic-updates switch (on unless turned off).
    SOURCE_RUN ? { source: true } : { autoUpdate: autoUpdateEnabled() },
    // The mode (auto | ask | off) and whether the server updates the engine
    // by itself (then there is no engine button here).
    { mode: updateMode(), selfManaged: serverDrivesEngine() }
  )
}
// The engine toast and Settings → Advanced: the SAME run as the app toast's
// Update (engine first, then the app if one is downloaded), so an engine-only
// click still stops the old server, starts the new one and reports it.
ipcMain.handle('engine:install', () => updateEverything({ engine: true, app: false }))
// One state for every button: the run's phase + the installer's log.
function engineRunState() { return upd.runState(updateRun, install) }
ipcMain.handle('engine:install-state', () => engineRunState())
ipcMain.on('engine:dismiss', () => { engineNotice = null; engineSkew = null })

// Bottom-right "update available" toast. Injected into whatever page is loaded
// (same mechanism as the title-bar buttons), styled to match the app's dark
// chrome. It talks to the main process through the preload `mfupdate` bridge.
const UPDATE_CSS = `
/* Both notices (a new app release, and engine/shell version drift) live in one
   bottom-right column so a machine showing both doesn't stack them on top of
   each other. */
#mf-toast-stack {
  position: fixed; right: 18px; bottom: 18px; z-index: 2147483646;
  display: flex; flex-direction: column-reverse; gap: 10px;
  align-items: flex-end; pointer-events: none;
}
#mf-toast-stack > * { pointer-events: auto; }
#mf-update-toast, #mf-engine-toast, #mf-done-note {
  position: relative;
  width: 300px; max-width: calc(100vw - 36px);
  background: #171b24; color: #d7dae3;
  border: 1px solid #2a3140; border-radius: 12px;
  box-shadow: 0 12px 40px rgba(0,0,0,.45);
  padding: 14px 16px 12px; font: 13px system-ui, 'Segoe UI', sans-serif;
  animation: mf-up-in .18s ease-out;
}
/* The engine-only offer (the app is current). */
#mf-engine-toast { border-left: 3px solid #d6a53c; }
#mf-done-note { padding-right: 34px; }
#mf-done-note .mf-up-body { margin-bottom: 0; }
/* "Updated to X" after an update (automatic or not): done, nothing to click. */
#mf-done-note { border-left: 3px solid #3fb27f; }
#mf-engine-toast .mf-up-title { color: #e2b658; }
#mf-engine-toast .mf-up-log {
  margin: 0 0 10px; padding: 8px 10px; max-height: 120px; overflow-y: auto;
  background: #10131a; border: 1px solid #232a37; border-radius: 8px;
  font: 11px ui-monospace, Menlo, Consolas, monospace; color: #97a0b5;
  white-space: pre-wrap; word-break: break-word;
}
@keyframes mf-up-in { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
#mf-update-toast .mf-up-close, #mf-engine-toast .mf-up-close {
  position: absolute; top: 8px; right: 8px; width: 24px; height: 24px;
  border: 0; background: transparent; color: #8a90a2; cursor: pointer;
  border-radius: 6px; font-size: 11px; line-height: 1;
}
#mf-toast-stack .mf-up-close:hover { background: rgba(255,255,255,.08); color: #d7dae3; }
#mf-toast-stack .mf-up-title { font-weight: 600; font-size: 14px; margin-bottom: 4px; padding-right: 20px; }
#mf-toast-stack .mf-up-body { color: #b6bccb; margin-bottom: 12px; line-height: 1.4; }
#mf-toast-stack .mf-up-row { display: flex; gap: 8px; }
#mf-toast-stack .mf-up-status { color: #97a0b5; font-size: 12px; margin: -4px 0 10px; line-height: 1.4; }
#mf-toast-stack .mf-up-btn {
  flex: 1; padding: 7px 10px; border-radius: 8px; cursor: pointer;
  border: 1px solid #333c4d; background: #232a37; color: #d7dae3;
  font: 500 13px system-ui, 'Segoe UI', sans-serif; transition: background .12s ease;
}
#mf-toast-stack .mf-up-btn:hover { background: #2c3444; }
#mf-toast-stack .mf-up-btn:disabled { opacity: .6; cursor: default; }
#mf-toast-stack .mf-up-primary { background: #7d56f4; border-color: #7d56f4; color: #fff; }
#mf-toast-stack .mf-up-primary:hover { background: #6b45e0; }
#mf-toast-stack .mf-up-skip {
  display: block; margin: 10px 0 0; padding: 0; border: 0; background: transparent;
  color: #8a90a2; font-size: 11px; cursor: pointer; text-decoration: underline;
}
#mf-toast-stack .mf-up-skip:hover { color: #b6bccb; }
`

const UPDATE_JS = `
(function () {
  if (window.__mfUpdateInit) return; window.__mfUpdateInit = true;
  if (!window.mfupdate && !window.mfengine) return;
  function drop(el) { if (el && el.parentNode) el.parentNode.removeChild(el); }
  function stack() {
    var s = document.getElementById('mf-toast-stack');
    if (!s) {
      s = document.createElement('div');
      s.id = 'mf-toast-stack';
      document.body.appendChild(s);
    }
    return s;
  }
  function card(id) {
    drop(document.getElementById(id));
    var c = document.createElement('div');
    c.id = id;
    stack().appendChild(c);
    return c;
  }
  function closeBtn(c, onClose) {
    var b = document.createElement('button');
    b.className = 'mf-up-close'; b.title = 'Dismiss'; b.innerHTML = '&#10005;';
    b.addEventListener('click', function () { drop(c); if (onClose) onClose(); });
    return b;
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  // --- new app release ---------------------------------------------------
  function show(info) {
    if (!info || !info.version) return;
    var c = card('mf-update-toast');
    var row = el('div', 'mf-up-row');
    var upd = el('button', 'mf-up-btn mf-up-primary', 'Update');
    var status = el('div', 'mf-up-status');
    status.hidden = true;
    var polling = null;
    function stopPolling() { if (polling) { clearInterval(polling); polling = null; } }
    // One click does everything (engine, then the app) — see updateEverything
    // in main.js. The toast only reports progress; the work lives in the main
    // process so a reload mid-update can't lose it.
    upd.addEventListener('click', function () {
      if (upd.disabled) return;
      if (!window.mfupdate.install) { window.mfupdate.openDownload(info.url); return; }
      upd.disabled = true; later.disabled = true;
      upd.textContent = 'Updating\u2026';
      status.hidden = false; status.textContent = 'Starting\u2026';
      window.mfupdate.install().catch(function () {});
      polling = setInterval(function () {
        window.mfupdate.state().then(function (st) {
          var run = (st && st.run) || {};
          if (run.message) status.textContent = run.message;
          if (run.state === 'failed') {
            stopPolling();
            upd.disabled = false; later.disabled = false; upd.textContent = 'Retry';
          } else if (run.state === 'idle' && run.step) {
            stopPolling();
            later.disabled = false; upd.textContent = run.step === 'done' ? 'Done' : 'Update';
            // Not installed (the download page opened instead): the button
            // works again rather than sitting disabled under "Update".
            upd.disabled = run.step === 'done';
          }
        }).catch(function () {});
      }, 1000);
    });
    var later = el('button', 'mf-up-btn', 'Later');
    later.addEventListener('click', function () { stopPolling(); drop(c); });
    row.appendChild(upd); row.appendChild(later);
    var skip = el('button', 'mf-up-skip', 'Skip this version');
    skip.addEventListener('click', function () { window.mfupdate.skip(info.version); drop(c); });
    c.appendChild(closeBtn(c, stopPolling));
    c.appendChild(el('div', 'mf-up-title', 'Update available'));
    // Show what they’re on: the wordmark carries the ENGINE version (which
    // updates on its own), so without this a user whose engine already reads
    // 0.1.2 sees "0.1.2 is available" and thinks it’s nagging about the
    // version they’re already running — it’s the desktop app that’s behind.
    // An engine that ran ahead of this app (install.sh by hand, mindflock
    // update) makes this the fix, not just a nudge: say so first.
    // Plain: what is out, what they're on, what the click does. In auto mode
    // this only shows when it couldn't install itself (main's offerApp).
    c.appendChild(el('div', 'mf-up-body',
      (info.skew ? info.skew + ' ' : '')
      + 'MindFlock ' + info.version + ' is ready'
      + (info.current && info.current !== info.version
          ? ' (you\\u2019re on ' + info.current + ')' : '')
      + '. Update installs it and restarts MindFlock.'));
    c.appendChild(status); c.appendChild(row); c.appendChild(skip);
  }

  // --- what the last update did ("Updated MindFlock to 0.8.1") -------------
  // Taken once from main (update:done hands it out a single time), and only
  // by the app itself — not the offline page shown while the engine restarts,
  // which would swallow it a second before the app replaces it.
  function showDone(note) {
    if (!note || !note.message) return;
    var c = card('mf-done-note');
    c.appendChild(closeBtn(c));
    c.appendChild(el('div', 'mf-up-body', note.message));
  }

  // --- engine update available -------------------------------------------
  // Fires when the INSTALLED engine is older than the latest RELEASED engine
  // (info = { current, latest, ref }). Optional and non-nagging: "Later"
  // dismisses for this run. Updating pulls only the small engine package (uv
  // reuses its dependency cache) — NOT the ~100 MB desktop shell — then the
  // server self-restarts and the window reconnects.
  // (An engine AHEAD of the app is never toasted: with no app release out
  // there is nothing to click. main.js logs it; Settings shows it.)
  function showEngine(info) {
    if (!info || !info.latest) return;
    var c = card('mf-engine-toast');
    var body = el('div', 'mf-up-body',
      'MindFlock ' + info.latest + ' is ready (you\\u2019re on ' + info.current + '). '
      + 'Update installs it and restarts MindFlock in a few seconds.');
    var log = el('pre', 'mf-up-log');
    log.hidden = true;
    var row = el('div', 'mf-up-row');
    var fix = el('button', 'mf-up-btn mf-up-primary', 'Update');
    var later = el('button', 'mf-up-btn', 'Later');
    later.addEventListener('click', function () { drop(c); window.mfengine.dismiss(); });

    var polling = null;
    function stopPolling() { if (polling) { clearInterval(polling); polling = null; } }
    // Same run as the app toast's Update (updateEverything in main.js): it
    // installs the engine, stops the old server, waits for the port, starts
    // the new one and reports its version. The toast only shows progress.
    fix.addEventListener('click', function () {
      if (fix.disabled) return;
      fix.disabled = true; fix.textContent = 'Updating\\u2026';
      log.hidden = false;
      window.mfengine.install().catch(function () {});
      polling = setInterval(function () {
        window.mfengine.installState().then(function (st) {
          if (!st) return;
          log.textContent = (st.lines || []).slice(-40).join('\\n');
          log.scrollTop = log.scrollHeight;
          if (st.message) body.textContent = st.message;
          if (st.state === 'done') {
            stopPolling();
            fix.textContent = 'Done';
          } else if (st.state === 'failed') {
            stopPolling();
            fix.disabled = false;
            fix.textContent = 'Retry';
            if (!st.message) {
              body.textContent = 'The engine update didn\\u2019t finish (exit ' + st.code + '). '
                + 'The log above has the details.';
            }
          }
        }).catch(function () {});
      }, 1000);
    });
    row.appendChild(fix); row.appendChild(later);
    c.appendChild(closeBtn(c, function () { stopPolling(); window.mfengine.dismiss(); }));
    c.appendChild(el('div', 'mf-up-title', 'Update available'));
    c.appendChild(body); c.appendChild(log); c.appendChild(row);
  }

  // Cover the case where the main process reached its verdict before this
  // page's listener existed (initial load, or a reload after the check fired).
  if (window.mfupdate) {
    window.mfupdate.onAvailable(show);
    window.mfupdate.get().then(function (info) { if (info) show(info); }).catch(function () {});
    if (window.mfupdate.done && /^https?:$/.test(location.protocol)) {
      var takeDone = function () { window.mfupdate.done().then(showDone).catch(function () {}); };
      if (window.mfupdate.onDone) window.mfupdate.onDone(takeDone);
      takeDone();
    }
  }
  if (window.mfengine) {
    window.mfengine.onNotice(showEngine);
    window.mfengine.get().then(function (info) { if (info) showEngine(info); }).catch(function () {});
  }
})();
`

let win = null
let retryTimer = null
// Cold-start backoff: the server binds ~1-3s after spawn (venv + imports), so
// probe fast at first and ease out to RETRY_MS instead of always waiting a flat
// 2.5s per attempt — that flat wait was pure dead time at the start of a launch.
// Reset to RETRY_MIN_MS on a successful app load (did-finish-load below).
const RETRY_MIN_MS = 500
let retryDelay = RETRY_MIN_MS

function scheduleRetry() {
  if (retryTimer) clearTimeout(retryTimer)
  retryTimer = setTimeout(loadApp, retryDelay)
  retryDelay = Math.min(RETRY_MS, retryDelay * 2)
}

// The first-launch marker: written once the app page has loaded, so only the
// launch that installed the engine gets the `?setup=1` hand-off (the web UI
// opens its setup checklist on it) and every later launch opens `/` as before.
const firstLaunchFile = () => path.join(app.getPath('userData'), 'first-launch.json')
let firstLaunchDone = null   // lazily read; null = not looked yet
function isFirstLaunchDone() {
  if (firstLaunchDone == null) firstLaunchDone = fl.readFirstLaunchDone(fs, firstLaunchFile())
  return firstLaunchDone
}
function markFirstLaunchDone() {
  if (isFirstLaunchDone()) return
  firstLaunchDone = true
  if (fl.writeFirstLaunchDone(fs, firstLaunchFile())) console.log('[mindflock] first launch done')
}

// The app URL to load: carries `?setup=1` while the first-run hand-off is
// still owed (see firstRunDeps) and this launch never reached the app before.
// A join link still owed to the app (see openDeepLink) rides as `#join=`.
function appUrl(extra) {
  const u = new URL(APP_URL)
  const q = fl.setupQuery(firstRunDeps, isFirstLaunchDone())
  for (const k of Object.keys(q)) u.searchParams.set(k, q[k])
  // ...and where the offline page's first-run card was (see firstRunCard).
  const card = cardQuery(firstRunCard, !!q.setup, cardAgents())
  for (const k of Object.keys(card)) u.searchParams.set(k, card[k])
  for (const k of Object.keys(extra || {})) u.searchParams.set(k, extra[k])
  if (pendingJoinCode) u.hash = 'join=' + encodeURIComponent(pendingJoinCode)
  return u.toString()
}

function loadApp() {
  if (retryTimer) { clearTimeout(retryTimer); retryTimer = null }
  win.loadURL(appUrl()).catch(() => {})
}

const OFFLINE_FILE = path.join(__dirname, 'offline.html')

// Show the offline page, but only if we aren't already on it. A failed
// loadURL never commits, so getURL() still reports the last good page -- which
// during an outage is offline.html itself. Reloading it on every 2.5s retry
// re-ran its script from scratch: the page flickered, and (now that it streams
// installer output) a multi-minute install would have its log wiped several
// times a minute. The page polls for its own state, so leaving it alone is
// both calmer and correct.
// `force` skips that check for the one case where the page really must be
// re-loaded even though it is already the current URL: a renderer that died
// while showing it, where the URL is still offline.html but nothing is alive
// to render it.
// The page's server-error state (offline.html?error=…) is the same file but
// not the same page: a server that stops answering while it shows must still
// bring up the plain offline page and its diagnostics.
function showOffline(force) {
  const cur = win.webContents.getURL() || ''
  if (!force && cur.startsWith('file://') && cur.indexOf('offline.html') !== -1 &&
    !/[?&]error=/.test(cur)) return
  win.loadFile(OFFLINE_FILE).catch(() => {})
}

// Where the server's own log is, as the error pages name it. Inside WSL on
// Windows the path is a Linux one (serverLogPath() is '' there).
function serverLogLabel() {
  return WIN_WSL ? WSL_SERVER_LOG + ' (inside WSL)' : (serverLogPath() || WSL_SERVER_LOG)
}

// The server answered the app page with an HTTP error: offline.html's
// "server-error" state (wireWindow decides when; loaderror.js describes it).
function showServerError(info) {
  if (!win || win.isDestroyed()) return
  win.loadFile(OFFLINE_FILE, { query: le.errorQuery(info, serverLogLabel()) }).catch(() => {})
}

// The shell's own chrome, on every page a window loads: thin scrollbars, the
// fallback – □ ✕ for a page that draws none (FALLBACK_FRAME_JS: hidden where
// the app draws its own); the update toast (UPDATE_JS) only in the main one — it owns updates, and a pop-out taking the one-time "Updated to"
// note would hide it from the main window.
function injectChrome(w, isMain) {
  if (!w || w.isDestroyed() || w.webContents.isDestroyed()) return
  w.webContents.insertCSS(SCROLLBAR_CSS + FALLBACK_FRAME_CSS + (isMain ? UPDATE_CSS : '')).catch(() => {})
  w.webContents.executeJavaScript(FALLBACK_FRAME_JS + (isMain ? UPDATE_JS : '')).catch(() => {})
}

// One repaint per burst and per window: restore + show + focus arrive
// together, and 'moved' fires continuously while a window is dragged. See
// wireWindow's handlers.
const repaintTimers = new Map()   // BrowserWindow -> timer
function repaintSoon(w) {
  if (!w) return
  if (repaintTimers.has(w)) clearTimeout(repaintTimers.get(w))
  repaintTimers.set(w, setTimeout(() => {
    repaintTimers.delete(w)
    if (w.isDestroyed() || w.webContents.isDestroyed()) return
    if (w.isMinimized() || !w.isVisible()) return
    try { w.webContents.invalidate() } catch (e) { /* best effort */ }
    // Only the app page listens; offline.html ignores the event.
    w.webContents.executeJavaScript(
      "window.dispatchEvent(new Event('mindflock:repaint'))", true).catch(() => {})
  }, 120))
}
// Every window (a GPU restart, a wake from sleep, a display change).
function scheduleRepaint() {
  for (const w of BrowserWindow.getAllWindows()) repaintSoon(w)
}

// The window's size and place across launches: saved on close to a small
// JSON in userData (the dev build has its own userData, so its window keeps
// its own), restored only when the saved rectangle still lands on a display
// that is connected now — a window saved on an unplugged monitor would open
// off-screen. Anything unreadable falls back to the 1280×820 default.
// The same file holds the pop-outs open at the last quit (`popouts`, see
// electron/popouts.js), reopened once the main window has loaded the app.
const WINDOW_DEFAULT = { width: 1280, height: 820 }
const WINDOW_MIN = { width: 900, height: 600 }
const windowStatePath = () => path.join(app.getPath('userData'), 'window-state.json')

// Pure: the saved { bounds, maximized } and screen.getAllDisplays() in, the
// BrowserWindow size/position options out ({} = the defaults stand).
function restorableBounds(saved, displays) {
  const b = saved && saved.bounds
  if (!b || ![b.x, b.y, b.width, b.height].every(Number.isFinite)) return {}
  const w = Math.max(WINDOW_MIN.width, Math.round(b.width))
  const h = Math.max(WINDOW_MIN.height, Math.round(b.height))
  // Enough of it on one display to grab the title strip: 64px each way.
  const onScreen = (displays || []).some((d) => {
    const a = d && (d.workArea || d.bounds)
    if (!a) return false
    const ix = Math.min(b.x + w, a.x + a.width) - Math.max(b.x, a.x)
    const iy = Math.min(b.y + h, a.y + a.height) - Math.max(b.y, a.y)
    return ix >= 64 && iy >= 64
  })
  return onScreen ? { x: Math.round(b.x), y: Math.round(b.y), width: w, height: h } : {}
}

function readWindowState() {
  try { return JSON.parse(fs.readFileSync(windowStatePath(), 'utf8')) } catch (e) { return null }
}

// The file with `patch` merged in: the main window and the pop-outs each
// write their own keys and keep the other's.
function writeWindowState(patch) {
  const cur = readWindowState()
  const next = Object.assign({}, cur && typeof cur === 'object' && !Array.isArray(cur) ? cur : {}, patch)
  try { fs.writeFileSync(windowStatePath(), JSON.stringify(next)) } catch (e) { /* best effort */ }
}

function saveWindowState() {
  if (!win || win.isDestroyed()) return
  // Normal bounds: a maximized window's restore size, not the screen's.
  // Best effort — the next launch opens at the default.
  writeWindowState({ bounds: win.getNormalBounds(), maximized: win.isMaximized() })
}

// What every window shares: the frameless chrome, the icon, the preload and
// its security posture. The main window and each pop-out add size and title.
function windowChrome() {
  return {
    // Custom title strip on every platform; native drag/resize still work.
    // macOS is the exception: `frame:false` there ALSO removes the traffic
    // lights, so the shell drew its own – □ ✕ on the right — the Windows
    // position, which is exactly backwards for a Mac user. `titleBarStyle:
    // 'hidden'` keeps the frame hidden but leaves the REAL red/yellow/green
    // buttons top-left, where they belong; FALLBACK_FRAME_JS then skips ours,
    // and the top bar keeps their 76 px free (TopBar.css `data-mac-lights`).
    // Elsewhere the page draws – □ ✕ itself (WindowControls.tsx).
    ...(process.platform === 'darwin'
      ? { titleBarStyle: 'hidden', trafficLightPosition: { x: 13, y: 13 } }
      : { frame: false }),
    backgroundColor: '#0f1117',
    icon: DEV_ICON || path.join(__dirname, 'icon.ico'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      // Forward dev mode to the renderer: the preload runs in a child process
      // that can't see main's argv/env, so pass an explicit marker it reads
      // (from process.argv) to expose window.mfshell.dev for the UI wordmark.
      additionalArguments: DEV ? ['--mindflock-dev'] : [],
      // Explicit security posture (don't rely on Electron defaults):
      // renderer gets no Node, and the preload bridge is the only surface.
      nodeIntegration: false,
      contextIsolation: true,
      // sandbox MUST stay false: preload.js uses the `clipboard` module for
      // the mfclip bridge (terminal copy/paste incl. image paste), and
      // sandboxed preloads only see contextBridge/ipcRenderer/nativeImage/
      // webFrame/webUtils — no clipboard. TODO: route clipboard through
      // ipcMain.handle in the main process, then flip this to true.
      sandbox: false,
      // Devtools are for developing the shell, not for users: hard-disabled
      // in packaged builds (no shortcut, no programmatic open). `npm start`
      // dev runs keep them.
      devTools: !app.isPackaged,
    },
  }
}

// The wiring every window gets — the main one and each pop-out — as closures
// over THAT window (never the global `win`). `ctx` is what differs:
//   isMain          the main window (update toast, did-fail-load diagnostics)
//   load()          (re)load the window's own page
//   showOffline(f)  its offline page (`f`: even when already showing it)
//   scheduleRetry() retry load() with its own backoff
//   failed()        extra work on a failed load (main: re-ensure the server)
//   pageUrl()       the URL load() loads (what the error probe asks for)
//   showError(info) its server-error page (loaderror.describe's info)
// Returns { servedError() }: whether the window's last load of the app's
// origin came back as an HTTP error (its did-finish-load must not treat that
// as the app having loaded).
const pageLoaders = new WeakMap()   // webContents -> ctx.load (Retry, see diag:action)
function wireWindow(w, ctx) {
  logger.attachWindow(w)
  pageLoaders.set(w.webContents, ctx.load)

  w.webContents.on('dom-ready', () => injectChrome(w, ctx.isMain))
  w.webContents.on('before-input-event', (_e, input) => {
    if (input.type !== 'keyDown') return

    // Fullscreen toggle — F11 everywhere (the Windows/Linux standard) and
    // ⌃⌘F on macOS (the platform standard). Checked before the mod-key gate
    // below because F11 carries no modifier. setFullScreen works with our
    // frameless window; the custom title strip stays draggable in fullscreen.
    const fsMac = process.platform === 'darwin' && input.control && input.meta &&
      (input.key === 'f' || input.key === 'F')
    if (input.key === 'F11' || fsMac) {
      _e.preventDefault()
      w.setFullScreen(!w.isFullScreen())
      return
    }

    const mod = input.control || input.meta        // Ctrl (Win/Linux) or ⌘ (Mac)
    if (!mod) return
    // Nothing here takes Ctrl/⌘+W: in a pop-out the page handles it (it docks
    // the session back), and the macOS Window menu (role windowMenu) has no
    // Close item to grab it first.

    // Ctrl+Shift+O opens the logs folder (support hook). Not Ctrl+Shift+L:
    // that is the page's theme key (lib/keymap "theme"), one key, one action.
    if (input.shift && (input.key === 'O' || input.key === 'o')) {
      openLogFolder()
      return
    }

    // Dev loop: Ctrl+Shift+R reloads the UI via loadApp (which also escapes
    // the offline page) — frontend/Python edits need no app rebuild, the
    // shell only freezes main/preload/offline. Explicit here so it doesn't
    // depend on Electron's default-menu accelerators surviving a frameless
    // window. Plain Ctrl+R belongs to the web layer's keymap, which reloads
    // only while no terminal pane is focused — inside a terminal it stays
    // bash reverse-i-search. No devtools shortcut on purpose: users
    // shouldn't be poking at the shell's internals. A pop-out reloads its own
    // page (ctx.load).
    if (input.shift && (input.key === 'R' || input.key === 'r')) {
      _e.preventDefault()
      ctx.load()
      return
    }
    // Ctrl+Shift+I: devtools in UNPACKAGED (npm start) dev runs only. In the
    // installed app devtools are hard-disabled via webPreferences anyway;
    // this guard just keeps the shortcut itself from existing for users.
    if (!app.isPackaged && input.shift && (input.key === 'I' || input.key === 'i')) {
      _e.preventDefault()
      w.webContents.toggleDevTools()
      return
    }

    // Native page zoom (centered — same as the built-in zoom, unlike CSS zoom).
    // Electron's default menu handles Ctrl+- / Ctrl+0 but its Ctrl+Plus zoom-in
    // accelerator is unreliable, so drive all of it here. Match input.code (the
    // physical key) so Ctrl++ (== Ctrl+Shift+=) zooms in just like Ctrl+=.
    // preventDefault stops the key reaching the page/terminal.
    const wc = w.webContents
    if (input.code === 'Equal' || input.code === 'NumpadAdd') {
      _e.preventDefault()
      wc.setZoomLevel(Math.min(wc.getZoomLevel() + 0.5, 5))
    } else if (input.code === 'Minus' || input.code === 'NumpadSubtract') {
      _e.preventDefault()
      wc.setZoomLevel(Math.max(wc.getZoomLevel() - 0.5, -3))
    } else if (input.code === 'Digit0' || input.code === 'Numpad0') {
      _e.preventDefault()
      wc.setZoomLevel(0)                            // reset to 100%
    }
  })
  w.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url)
    return { action: 'deny' }
  })
  // Navigation guard, mirroring the window-open handler above: the window may
  // only navigate within the local server's origin. Anything else (external
  // links, redirects, dragged files) is cancelled and http(s) URLs open in
  // the system browser instead. Main-process loadURL/loadFile calls (the app
  // itself, the offline page) don't emit will-navigate, so they're unaffected.
  w.webContents.on('will-navigate', (event, url) => {
    let dest = null
    try { dest = new URL(url) } catch (e) {}
    if (dest && APP_ORIGIN && dest.origin === APP_ORIGIN) return
    event.preventDefault()
    if (dest && (dest.protocol === 'http:' || dest.protocol === 'https:')) {
      shell.openExternal(url)
    }
  })
  // The server answered, but with an HTTP error (loaderror.js says which
  // loads count). For Electron that is a successful load — did-fail-load
  // never fires — so the raw error document would just sit there. Read what
  // it said, swap it for the server-error page, and probe the page in the
  // background (no reloads: the page stays put) until it answers properly,
  // then load it. A server that keeps failing is asked every RETRY_MS.
  let servedError = null    // { status, text } of the last app-origin load, while an error
  let readPending = false   // its document is loading; read it at did-finish-load
  let probeTimer = null
  let probeDelay = RETRY_MIN_MS
  const stopProbe = () => { if (probeTimer) clearTimeout(probeTimer); probeTimer = null }
  const probeSoon = () => {
    stopProbe()
    probeTimer = setTimeout(probe, probeDelay)
    probeDelay = Math.min(RETRY_MS, probeDelay * 2)
  }
  const probe = () => {
    probeTimer = null
    if (w.isDestroyed() || !servedError) return
    let url = ''
    try { url = ctx.pageUrl() } catch (e) { url = '' }
    Promise.resolve()
      .then(() => w.webContents.session.fetch(url, {
        credentials: 'include', cache: 'no-store', headers: { Accept: 'text/html' },
      }))
      .then((res) => {
        try { if (res.body) res.body.cancel().catch(() => {}) } catch (e) { /* drained */ }
        return res.status
      }, () => 0)
      .then((status) => {
        if (w.isDestroyed() || !servedError || probeTimer) return
        if (le.afterProbe(status) === 'load') {
          console.log('[mindflock] server answers ' + (status || 'nothing') + ' now -> loading the page' +
            (ctx.isMain ? '' : ' (pop-out)'))
          ctx.load()
        } else {
          probeSoon()
        }
      })
  }
  w.webContents.on('did-navigate', (_e, url, code, statusText) => {
    let sameOrigin = false
    try { sameOrigin = !!APP_ORIGIN && new URL(url).origin === APP_ORIGIN } catch (e) { /* not a URL */ }
    if (!sameOrigin) return   // the offline / error pages themselves
    if (le.isServerErrorLoad(url, code, APP_URL)) {
      servedError = { status: code, text: statusText || '' }
      readPending = true
      stopProbe()
      return
    }
    // A proper answer: the error is over, and the next one probes fast again.
    servedError = null
    readPending = false
    stopProbe()
    probeDelay = RETRY_MIN_MS
  })
  w.webContents.on('did-finish-load', () => {
    if (!readPending || !servedError) return
    readPending = false
    const err = servedError
    w.webContents.executeJavaScript(le.READ_BODY_JS, true).catch(() => '').then((body) => {
      if (w.isDestroyed() || servedError !== err) return
      const info = le.describe(err.status, err.text, body, APP_URL)
      console.error('[mindflock] server answered ' + le.statusLine(info.status, info.text) +
        ' for the app page' + (ctx.isMain ? '' : ' (pop-out)') + ' -> error page, retrying' +
        (info.said ? ' | it said: ' + le.oneLine(info.said, 300) : ''))
      ctx.showError(info)
      probeSoon()
    })
  })
  w.on('closed', stopProbe)

  // Server not up yet -> offline page, retry until it answers.
  w.webContents.on('did-fail-load', (_e, code, desc, _url, isMainFrame) => {
    if (!isMainFrame || code === -3 /* ABORTED */) return
    // The offline loop takes over from a server-error probe.
    stopProbe()
    servedError = null
    readPending = false
    console.log('[mindflock] load failed', code, desc, '-> offline, retrying' +
      (ctx.isMain ? '' : ' (pop-out)'))
    ctx.showOffline()
    if (ctx.failed) ctx.failed()
    ctx.scheduleRetry()
  })

  // Renderer crash / hang recovery. logger.attachWindow already writes the
  // FATAL/WARN line for these events; here we get the user back to a working
  // window: auto-reload, but at most 3 times per 5 minutes — a renderer that
  // keeps dying is a real bug, and a reload storm would just spin the CPU.
  // Past the cap we fall back to the offline page + retry loop that
  // did-fail-load already uses, so the window never sits on a dead renderer.
  // Counted per window: a pop-out that keeps crashing doesn't use up main's.
  const CRASH_WINDOW_MS = 5 * 60 * 1000
  const CRASH_MAX_RELOADS = 3
  let crashReloadTimes = []
  const recoverRenderer = (why) => {
    if (w.isDestroyed()) return
    const now = Date.now()
    crashReloadTimes = crashReloadTimes.filter((t) => now - t < CRASH_WINDOW_MS)
    if (crashReloadTimes.length >= CRASH_MAX_RELOADS) {
      console.error('[mindflock]', why, '— reload cap reached (' + CRASH_MAX_RELOADS +
        ' per 5 min); showing offline page')
      ctx.showOffline(true)
      ctx.scheduleRetry()
      return
    }
    crashReloadTimes.push(now)
    console.error('[mindflock]', why, '— auto-reloading (' +
      crashReloadTimes.length + '/' + CRASH_MAX_RELOADS + ')')
    ctx.load()
  }
  w.webContents.on('render-process-gone', (_e, details) => {
    const reason = details && details.reason
    if (reason === 'clean-exit') return   // normal teardown, not a crash
    recoverRenderer('renderer gone (' + (reason || 'unknown') + ')')
  })
  w.webContents.on('unresponsive', () => recoverRenderer('window unresponsive'))
  w.webContents.on('responsive', () =>
    console.log('[mindflock] window responsive again'))

  const sendMax = () => {
    if (!w.isDestroyed() && !w.webContents.isDestroyed()) {
      w.webContents.send('maximized-changed', w.isMaximized())
    }
  }
  w.on('maximize', sendMax)
  w.on('unmaximize', sendMax)

  // macOS hides the traffic lights in fullscreen, so the top bar has to give
  // back the room it reserves for them (see TopBar's `data-mac-lights`) or the
  // menu sits behind a 78px hole.
  const sendFullScreen = () => {
    if (!w.isDestroyed() && !w.webContents.isDestroyed()) {
      w.webContents.send('fullscreen-changed', w.isFullScreen())
    }
  }
  w.on('enter-full-screen', sendFullScreen)
  w.on('leave-full-screen', sendFullScreen)

  // Repaint on the way back: the fix for panes that went blank WHITE until a
  // small scroll (docs/development.md "Blank white panes"). Coming back from
  // minimized, from behind another window (Windows' native occlusion tracking
  // hides the page while covered), onto another display, or out of a GPU
  // process restart, Chromium can show a surface whose raster was dropped and
  // nothing re-rasters a pane that has no new output. Two halves: invalidate()
  // repaints the native window, and the page event makes the web UI redraw
  // every terminal on screen (frontend lib/wsTerm installRepaintTriggers).
  for (const ev of ['restore', 'show', 'focus', 'maximize', 'unmaximize', 'moved',
    'enter-full-screen', 'leave-full-screen']) {
    w.on(ev, () => repaintSoon(w))
  }
  w.on('closed', () => {
    if (repaintTimers.has(w)) clearTimeout(repaintTimers.get(w))
    repaintTimers.delete(w)
  })
  // Windows shutdown / log-off closes the windows WITHOUT a before-quit:
  // the pop-outs closing then are not the person docking them back.
  w.on('session-end', () => popouts.keepAll())

  return { servedError: () => !!servedError }
}

function createWindow() {
  const saved = readWindowState()
  let place = {}
  try { place = restorableBounds(saved, require('electron').screen.getAllDisplays()) } catch (e) { /* defaults */ }
  // The pop-outs open at the last quit: reopened after the first app load.
  popouts.load(saved && saved.popouts)
  win = new BrowserWindow({
    ...WINDOW_DEFAULT,
    ...place,
    minWidth: WINDOW_MIN.width,
    minHeight: WINDOW_MIN.height,
    ...windowChrome(),
    title: DEV ? 'MindFlock (dev)' : 'MindFlock',
  })

  const mainWire = wireWindow(win, {
    isMain: true,
    load: loadApp,
    showOffline,
    scheduleRetry,
    pageUrl: appUrl,
    showError: showServerError,
    // Re-ensure the server on every failed load so a crash/never-started server
    // (e.g. after a WSL restart) gets relaunched instead of leaving the app
    // stuck on offline forever. Idempotent: it probes 8765 first and the spawn
    // cooldown suppresses duplicates while one is booting.
    // Warm the WSL/install diagnosis so the offline page's first poll has an
    // answer (it also re-polls; refreshDiag throttles itself via DIAG_STALE_MS).
    failed: () => { startServerIfNeeded(); refreshDiag() },
  })

  win.webContents.on('did-finish-load', () => {
    // An HTTP error from the server is not the app: wireWindow swaps it for
    // the server-error page. The server did answer, so a bootstrap exiting
    // from here on is still not a boot crash.
    if (mainWire.servedError()) {
      serverStart.answered = true
      return
    }
    // Real app loaded (not the bundled offline page) -> the server answered;
    // reset the cold-start backoff so the next outage probes fast again.
    if (win.webContents.getURL().startsWith(APP_URL)) {
      retryDelay = RETRY_MIN_MS
      // The server answered: whatever our spawned bootstrap does from here on
      // (exiting because another server owns the port, say) is not a crash.
      serverStart.answered = true
      // The app page loading IS the proof the server is up, so this is the
      // cheapest reliable moment to compare engine and shell versions.
      checkEngineVersion().catch(() => {})
      // Re-push a verdict reached before this page's listener existed (a
      // reload, or the check winning the race against the renderer).
      pushEngineNotice()
      // The server's own sign-in page (access-token gate on) -> sign in.
      autoSignIn().catch(() => {})
      // The app itself (not its sign-in page) took the first-run hand-off.
      if (win.webContents.getTitle() !== SIGN_IN_TITLE) {
        firstRunDeps = false
        markFirstLaunchDone()
        // ...and the join link (an offline or sign-in page kept it owed).
        pendingJoinCode = ''
        // The app is up and signed in: the pop-outs of the last run come back.
        restorePopouts()
      }
    }
    // Query stripped: a refused auto sign-in leaves `?token=` in the URL.
    console.log('[mindflock] loaded:', win.webContents.getURL().split('?')[0])
  })

  // Restored maximized when it was closed maximized (the restore size is
  // still the saved one, so un-maximizing lands where it was).
  if (saved && saved.maximized) win.maximize()
  win.on('close', saveWindowState)
  win.on('closed', () => {
    win = null
    // Every pop-out goes with the main window (it owns updates, notifications
    // and the server), and each one stays in the saved list for next launch.
    popouts.closeAll()
  })

  // The page sets document.title (with unread-badge counts), which otherwise
  // overrides the "(dev)" window title — keep the marker in alt-tab / taskbar.
  if (DEV) {
    win.on('page-title-updated', (e, t) => {
      e.preventDefault()
      win.setTitle(/\bdev\b/i.test(t) ? t : t + ' — dev')
    })
  }

  startServerIfNeeded()
  loadApp()
}

// ---------------------------------------------------------------------------
// Pop-out windows: a session in a window of its own (frontend lib/popout.ts;
// preload.js `mfwin`). The registry (electron/popouts.js) knows which title
// is in which window and keeps window-state.json's `popouts` in step; here is
// the Electron half: building one, its page and offline retry, placement on
// the real screens, and telling every window when the set changes.
// ---------------------------------------------------------------------------
const popouts = pop.createRegistry({
  create: createPopoutWindow,
  boundsOf: (w) => {
    if (w.isDestroyed()) return null
    const bounds = w.getNormalBounds()
    return { bounds, maximized: w.isMaximized(), displayId: displayIdOf(bounds) }
  },
  write: (list) => writeWindowState({ popouts: list }),
  changed: broadcastPopouts,
  retitle: (w, t) => { if (!w.isDestroyed()) w.setTitle(pop.windowTitle(t, DEV)) },
})
let popoutsRestored = false

// The full list of popped-out titles, to EVERY app window (the main one
// moves those sessions out of its grid; a pop-out may show it too).
function broadcastPopouts(titles) {
  for (const w of BrowserWindow.getAllWindows()) {
    if (w.isDestroyed() || w.webContents.isDestroyed()) continue
    w.webContents.send('win:popouts', titles)
  }
}

// A pop-out's page: the app itself, showing the one session.
function popoutPageUrl(title, extra) {
  return pop.popoutUrl(APP_ORIGIN || APP_URL, title, extra)
}

function electronScreen() {
  try { return require('electron').screen } catch (e) { return null }
}

// The id of the display most of `bounds` is on (saved with a pop-out's place,
// so it comes back on that display — popouts.js restorePlacement).
function displayIdOf(bounds) {
  try { return electronScreen().getDisplayMatching(bounds).id } catch (e) { return null }
}

// The primary display's work area (where a pop-out whose display is gone
// comes back), or null without a screen module.
function primaryWorkArea() {
  try { return electronScreen().getPrimaryDisplay().workArea } catch (e) { return null }
}

// A display was unplugged: a pop-out the OS left off every display that is
// still connected moves onto the primary one, whole.
function rescuePopouts() {
  let displays = []
  try { displays = electronScreen().getAllDisplays() } catch (e) { return }
  const primary = primaryWorkArea()
  for (const { win: pw } of popouts.windows()) {
    if (pw.isDestroyed() || pw.isFullScreen()) continue
    const next = pop.rescuePlacement(pw.getBounds(), displays, primary)
    if (!next) continue
    if (pw.isMaximized()) pw.unmaximize()
    pw.setBounds(next)
  }
}

// The work area of the display nearest `pt` (any display, as a last resort
// a 1280×800 box at the origin so placement still has something to clamp to).
function workAreaAt(pt) {
  const scr = electronScreen()
  try {
    return scr.getDisplayNearestPoint({ x: Math.round(pt.x), y: Math.round(pt.y) }).workArea
  } catch (e) {
    return { x: 0, y: 0, width: 1280, height: 800 }
  }
}

// Build and wire the window for `title` (the registry calls this; it tracks
// the window and its 'closed'). `at`: { bounds, maximized, restored }.
function createPopoutWindow(title, at) {
  const b = at.bounds || pop.clampToWorkArea({}, workAreaAt({ x: 0, y: 0 }))
  const pw = new BrowserWindow({
    x: b.x,
    y: b.y,
    width: b.width,
    height: b.height,
    minWidth: pop.MIN_SIZE.width,
    minHeight: pop.MIN_SIZE.height,
    ...windowChrome(),
    title: pop.windowTitle(title, DEV),
    // A restored one comes up behind the main window instead of taking focus
    // from it; a new one (the person just tore it off) comes up focused.
    show: !at.restored,
  })
  // The title follows a rename (the registry re-keys this window).
  const current = () => popouts.titleOf(pw) || title

  // Its own retry loop, like the main window's: fast at first, easing out.
  let retryTimer = null
  let retryDelay = RETRY_MIN_MS
  const load = () => {
    if (retryTimer) { clearTimeout(retryTimer); retryTimer = null }
    if (pw.isDestroyed()) return
    pw.loadURL(popoutPageUrl(current())).catch(() => {})
  }
  const scheduleRetry = () => {
    if (retryTimer) clearTimeout(retryTimer)
    retryTimer = setTimeout(load, retryDelay)
    retryDelay = Math.min(RETRY_MS, retryDelay * 2)
  }
  // A plain "waiting" page (the diagnostics live in the main window), loaded
  // only when not already on it — a failed load never commits, see showOffline.
  // The server-error page is a data: URL too, so which one is up is tracked.
  let onErrorPage = false
  const showData = (html) =>
    pw.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html)).catch(() => {})
  const showOffline = (force) => {
    if (pw.isDestroyed()) return
    const cur = pw.webContents.getURL() || ''
    if (!force && cur.startsWith('data:') && !onErrorPage) return
    onErrorPage = false
    showData(pop.offlinePage(current()))
  }
  // The server answered this page with an HTTP error (wireWindow decides).
  const showError = (info) => {
    if (pw.isDestroyed()) return
    onErrorPage = true
    showData(pop.errorPage(current(), Object.assign({}, info, { log: serverLogLabel() })))
  }

  const wire = wireWindow(pw, { isMain: false, load, showOffline, scheduleRetry, showError,
    pageUrl: () => popoutPageUrl(current()) })

  pw.webContents.on('did-finish-load', () => {
    if (pw.isDestroyed() || wire.servedError()) return
    if (pw.webContents.getURL().startsWith(APP_ORIGIN || APP_URL)) {
      retryDelay = RETRY_MIN_MS
      // The server's sign-in page (the token gate, its cookie gone): sign this
      // window in the way the main one is.
      autoSignIn(pw, (extra) => popoutPageUrl(current(), extra)).catch(() => {})
    }
  })
  // The window title is the session's: the page's document.title would
  // otherwise replace it.
  pw.on('page-title-updated', (e) => {
    e.preventDefault()
    if (!pw.isDestroyed()) pw.setTitle(pop.windowTitle(current(), DEV))
  })
  // Where it sits is saved (debounced) as it moves.
  for (const ev of ['moved', 'resized', 'maximize', 'unmaximize']) pw.on(ev, () => popouts.moved())
  pw.on('closed', () => { if (retryTimer) clearTimeout(retryTimer); retryTimer = null })

  if (at.restored) pw.showInactive()
  if (at.maximized) pw.maximize()
  load()
  return pw
}

// The pop-outs open at the last quit, back where they were (or on the
// nearest display, when theirs is gone). Once per run, after the main
// window's first app load.
function restorePopouts() {
  if (popoutsRestored) return
  popoutsRestored = true
  const scr = electronScreen()
  let displays = []
  try { displays = scr.getAllDisplays() } catch (e) { /* placement clamps */ }
  const primary = primaryWorkArea()
  const n = popouts.restore((entry) => pop.restorePlacement(entry, displays, workAreaAt, primary))
  if (n) console.log('[mindflock] reopened', n, 'pop-out window' + (n === 1 ? '' : 's'))
}

// The page's open({title, x?, y?, width?, height?}): x/y are where its
// top-left goes on the screen (a drag's event.screenX/Y); without them it
// opens under the cursor. Either way all of it lands on one display.
function openPopout(o) {
  const opts = o && typeof o === 'object' ? o : {}
  const title = opts.title
  if (!pop.isTitle(title)) return false
  if (popouts.has(title)) return popouts.focus(title)
  let cursor = { x: 0, y: 0 }
  try { cursor = electronScreen().getCursorScreenPoint() } catch (e) { /* the origin */ }
  const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined)
  const bounds = pop.placeNew({ x: num(opts.x), y: num(opts.y), width: num(opts.width), height: num(opts.height) },
    cursor, workAreaAt)
  return popouts.open(title, bounds)
}

ipcMain.handle('win:popout-open', (_e, o) => openPopout(o))
ipcMain.handle('win:popout-focus', (_e, title) => popouts.focus(title))
// The page chose to dock it back: the window closes and its place is
// forgotten. Closed on the next turn so this call's reply still reaches a
// pop-out asking to close itself.
ipcMain.handle('win:popout-close', (_e, title) => {
  if (!pop.isTitle(title) || !popouts.has(title)) return popouts.close(title)
  setImmediate(() => popouts.close(title))
  return true
})
ipcMain.handle('win:popout-rename', (_e, from, to) => popouts.rename(from, to))
ipcMain.handle('win:popout-list', () => popouts.list())
ipcMain.handle('win:focus-main', () => {
  if (!win || win.isDestroyed()) return false
  focusWindow()
  return true
})

// The window an IPC message came from: the – □ ✕ buttons act on THEIR
// window (a pop-out's ✕ closes the pop-out, not the main window).
function senderWindow(e) {
  const w = e && e.sender ? BrowserWindow.fromWebContents(e.sender) : null
  return w && !w.isDestroyed() ? w : null
}

ipcMain.on('win:minimize', (e) => { const w = senderWindow(e); if (w) w.minimize() })
ipcMain.on('win:toggle-maximize', (e) => {
  const w = senderWindow(e)
  if (!w) return
  w.isMaximized() ? w.unmaximize() : w.maximize()
})
ipcMain.on('win:close', (e) => { const w = senderWindow(e); if (w) w.close() })
// Current fullscreen state, pulled once when the top bar mounts. The
// 'fullscreen-changed' push above only carries TRANSITIONS, and a window that is
// already fullscreen when the page loads (or reloads — the offline-recovery path
// reloads on its own) never sees one, so it would hold the traffic-light gap
// open until the user toggled fullscreen. A pull can't race the renderer's
// listener registration the way a push at did-finish-load would.
ipcMain.handle('win:is-fullscreen', (e) => {
  const w = senderWindow(e)
  return !!(w && w.isFullScreen())
})
// Current maximized state, pulled once when the window buttons mount (a window
// restored maximized at launch sends no 'maximized-changed'): Maximize or
// Restore from the first paint.
ipcMain.handle('win:is-maximized', (e) => {
  const w = senderWindow(e)
  return !!(w && w.isMaximized())
})

// Help › Report a problem's "Attach a screenshot of this window": the asking
// window's own page as a PNG data URL (frontend/src/components/help/
// ReportProblem.tsx). Only when the person ticks the box; the picture goes
// back to that page and is saved to a file they attach themselves.
ipcMain.handle('win:capture', async (e) => {
  const w = senderWindow(e)
  if (!w) return ''
  try {
    const img = await w.webContents.capturePage()
    return img.isEmpty() ? '' : img.toDataURL()
  } catch (err) {
    return ''
  }
})

// OS notifications (renderer: frontend/src/lib/desktopNotify.ts). The page
// asks only while its window isn't focused, for the few things that need the
// person while MindFlock is minimized: a computer asking to join their
// devices (it expires in ten minutes), someone arriving on a peer link, an
// update, a session asking you something. Clicking one brings the window back
// and tells the page which screen to open (`target`: "devices" | "peer" |
// "update" | "session:<title>" — that session — | "decisions:[<title>]" —
// Needs you on that session's card, where a session asking lands).
const NOTIFY_TARGETS = new Set(['devices', 'peer', 'update'])
const SESSION_TARGET = /^session:[^\n]{1,512}$/
const DECISIONS_TARGET = /^decisions:[^\n]{0,512}$/

// A notify target the page may name: one of the screens, a session, or
// Needs you (on a session's card).
function notifyTarget(t) {
  const s = typeof t === 'string' ? t : ''
  return NOTIFY_TARGETS.has(s) || SESSION_TARGET.test(s) || DECISIONS_TARGET.test(s) ? s : ''
}

// A session asking: the taskbar button flashes (Windows / Linux) or the dock
// icon bounces once (macOS) until the window is looked at.
function drawAttention() {
  if (!win || win.isDestroyed() || win.isFocused()) return
  try {
    if (process.platform === 'darwin') {
      if (app.dock) app.dock.bounce('informational')
    } else {
      win.flashFrame(true)
      win.once('focus', () => {
        if (win && !win.isDestroyed()) win.flashFrame(false)
      })
    }
  } catch (_) {
    /* a platform without either: the notification alone */
  }
}
// Kept referenced until closed: a Notification that is garbage-collected
// stops delivering its click on some platforms.
const liveNotifications = new Set()

function focusWindow() {
  if (!win || win.isDestroyed()) return
  if (win.isMinimized()) win.restore()
  win.show()
  win.focus()
}

function showNotification(title, body, target) {
  if (!Notification.isSupported()) return false
  const n = new Notification({ title: String(title || 'MindFlock').slice(0, 120), body: String(body || '').slice(0, 300) })
  liveNotifications.add(n)
  const forget = () => liveNotifications.delete(n)
  n.on('click', () => {
    forget()
    focusWindow()
    if (target && win && !win.isDestroyed() && !win.webContents.isDestroyed()) {
      win.webContents.send('notify:click', target)
    }
  })
  n.on('close', forget)
  n.show()
  return true
}

ipcMain.handle('notify:show', async (_e, o) => {
  const opts = o && typeof o === 'object' ? o : {}
  const target = notifyTarget(opts.target)
  // The page only asks while unfocused; re-check here (it can race a focus).
  // Any app window counts: the person is looking at MindFlock in a pop-out
  // too.
  if (BrowserWindow.getFocusedWindow()) return { ok: false }
  if (target.startsWith('session:') || target.startsWith('decisions:')) { drawAttention(); if (presence) presence.refreshSoon() }
  // An update (the engine's update.available, from the page): one notice per
  // release — none when this shell already announced that version (its own
  // update toast, or its own notification below).
  const version = String(opts.version || '').replace(/^v/i, '')
  if (version) {
    // A run from source never announces a release (see SOURCE_RUN) — unless
    // the server knows the update mode: then it only announces what it can
    // install itself with one click (a development checkout included).
    if (SOURCE_RUN && !serverKnowsMode()) await freshServerUpdate(3000)
    if (SOURCE_RUN && !serverKnowsMode()) return { ok: false }
    if (updateMode() === 'off') return { ok: false }
    if (!claimUpdateNotice(version)) return { ok: false }
  }
  return { ok: showNotification(opts.title, opts.body, target) }
})

// The release this shell last announced (its own update toast, or an OS
// notification for it): one notice per version, whichever path saw it first.
let notifiedUpdate = ''

// True (and the version recorded) when nothing has announced `version` yet.
function claimUpdateNotice(version) {
  if (!version || version === notifiedUpdate || version === skippedVersion) return false
  notifiedUpdate = version
  return true
}

// ---------------------------------------------------------------------------
// OS-level presence (tray.js, presence.js; docs/desktop-updates.md "The tray,
// keeping awake, and the badge"): the tray / menu-bar icon with its needs-you dot
// and menu, keeping the computer awake while an agent works, and the needs-you
// count on the dock / taskbar. Started after the first window, never in the
// way of startup; it only reads GET /api/instances.
// ---------------------------------------------------------------------------
let presence = null

// A session picked in the tray menu: its pop-out when it has one, else the
// main window, told to open that session the way a notification click does
// (`notify:click` "session:<title>": the page selects it and opens its ask
// pop-up, which closes by itself when nothing is being asked).
function focusSession(title) {
  if (popouts.focus(title)) return
  if (!win || win.isDestroyed()) { createWindow(); return }
  focusWindow()
  if (!win.webContents.isDestroyed()) win.webContents.send('notify:click', 'session:' + title)
}

function openFromTray() {
  if (!win || win.isDestroyed()) createWindow()
  else focusWindow()
}

function startPresence() {
  if (presence) return
  presence = presenceTray.createPresence({
    electron: { Tray, Menu, nativeImage, powerSaveBlocker, powerMonitor, app },
    platform: process.platform,
    name: DEV ? 'MindFlock (dev)' : 'MindFlock',
    iconDir: path.join(__dirname, 'tray'),
    settingsFile: path.join(app.getPath('userData'), 'keep-awake.json'),
    fetchInstances: async (token) => {
      const r = await fetchLocalJSON('/api/instances', 8000, token, { status: true, maxBytes: 16_000_000 })
      return { status: r.status, rows: r.json }
    },
    // THE Needs you count for the dock / taskbar badge (T-173): the server's
    // one list, the same number as every badge in the page and the phone.
    fetchCount: async (token) => {
      const r = await fetchLocalJSON('/api/decisions', 8000, token, { status: true, maxBytes: 16_000_000 })
      return r.status === 200 && r.json && typeof r.json.count === 'number' ? r.json.count : null
    },
    // Only after a refused read, at most every few minutes (tray.js): drop the
    // cached token first, it is the one just refused.
    readToken: () => { tokenCache = { value: '', at: 0 }; return engineToken() },
    mainWindow: () => win,
    focusSession,
    openApp: openFromTray,
    quit: () => app.quit(),
  })
  presence.start()
}

// The keep-awake choice for a future Settings switch in the page (preload.js
// `mfawake`): 'plugged' | 'always' | 'off', and whether it holds right now.
ipcMain.handle('awake:get', () => (presence ? presence.state() : null))
ipcMain.handle('awake:set', (_e, mode) => {
  if (!presence) return null
  presence.setMode(String(mode || ''))
  return presence.state()
})

// Join by link: the server's /join page (an invite link) has an "Open in
// MindFlock" button, mindflock://join?code=<code>. The OS hands that URL to
// this shell — macOS as `open-url`, Windows / Linux on the command line of a
// launch: a second one (the single-instance lock forwards its argv here) or
// the first. The window then loads the app with `#join=<code>`, which opens
// People → Join someone prefilled (frontend/src/lib/joinLink.ts); joining is
// still the person's click. Any other mindflock:// link is ignored.
const PROTOCOL = 'mindflock'
const JOIN_CODE_RE = /^mfp[12]:[a-z2-7]+-[a-z2-7]{4}$/
let pendingJoinCode = ''

// The code of a mindflock://join?code=… link, lowercased, or ''.
function joinCodeFromDeepLink(raw) {
  let u
  try { u = new URL(String(raw || '')) } catch (e) { return '' }
  if (u.protocol !== PROTOCOL + ':' || u.hostname.toLowerCase() !== 'join' || !/^\/?$/.test(u.pathname)) return ''
  const code = String(u.searchParams.get('code') || '').trim().toLowerCase()
  return JOIN_CODE_RE.test(code) ? code : ''
}

function deepLinkFromArgv(argv) {
  return (argv || []).find((a) => typeof a === 'string' && a.toLowerCase().startsWith(PROTOCOL + '://')) || ''
}

function openDeepLink(raw) {
  const code = joinCodeFromDeepLink(raw)
  if (!code) {
    console.log('[mindflock] ignored a mindflock:// link that is not a join link')
    return
  }
  console.log('[mindflock] join link received')
  pendingJoinCode = code
  if (!win || win.isDestroyed()) return // the window's first load carries it
  focusWindow()
  // On the app already: only the hash changes (no reload) and the page's
  // hashchange takes it, with no did-finish-load to clear it — so clear here.
  const onApp = win.webContents.getURL().startsWith(APP_URL) && win.webContents.getTitle() !== SIGN_IN_TITLE
  win.loadURL(appUrl()).catch(() => {})
  if (onApp) pendingJoinCode = ''
}

// An unpackaged `electron <app dir>` run (the dev launcher) is registered the
// way it was started, or the OS would open a bare Electron.
function registerProtocol() {
  try {
    const ok = process.defaultApp && process.argv.length >= 2
      ? app.setAsDefaultProtocolClient(PROTOCOL, process.execPath,
        [path.resolve(process.argv[1])].concat(DEV ? ['--mindflock-dev'] : []))
      : app.setAsDefaultProtocolClient(PROTOCOL)
    if (!ok) console.log('[mindflock] mindflock:// links not registered (the OS refused)')
  } catch (e) {
    console.log('[mindflock] mindflock:// links not registered:', e && e.message)
  }
}

// One shell per profile (dev keeps its own userData, so dev and prod still
// run side by side): a second launch — a join link clicked while open —
// hands its argv to this one and quits.
const singleInstance = app.requestSingleInstanceLock()
if (!singleInstance) {
  app.quit()
} else {
  app.on('second-instance', (_e, argv) => {
    const link = deepLinkFromArgv(argv)
    if (link) openDeepLink(link)
    else focusWindow()
  })
}
// Before 'ready' too: a cold start from a link on macOS arrives this way.
app.on('open-url', (e, url) => {
  e.preventDefault()
  openDeepLink(url)
})

app.whenReady().then(() => {
  if (!singleInstance) return
  // Drop Electron's default application menu: it carries devtools
  // (Ctrl+Shift+I / F12) and reload (Ctrl+R) accelerators — the first is a
  // user-facing hole, the second steals bash reverse-i-search from the
  // terminal panes. Our own shortcuts (zoom, Ctrl+Shift+R reload,
  // Ctrl+Shift+O logs) are hand-rolled in before-input-event. macOS keeps a
  // minimal menu because Cmd+C/V/Q only work through menu roles there.
  if (process.platform === 'darwin') {
    Menu.setApplicationMenu(Menu.buildFromTemplate([
      { role: 'appMenu' }, { role: 'editMenu' }, { role: 'windowMenu' },
    ]))
  } else {
    Menu.setApplicationMenu(null)
  }
  const lp = logger.init(app)
  console.log('[mindflock] logs:', lp.file, '| server log:', serverLogPath() || WSL_SERVER_LOG,
    '| engine:', ENGINE.engine, '(' + ENGINE.why + ')')
  // macOS draws the dock icon from the app bundle, not the BrowserWindow icon,
  // so set it explicitly for an unpackaged dev run to get the red "dev" badge.
  if (DEV && DEV_ICON && process.platform === 'darwin' && app.dock) {
    try { app.dock.setIcon(DEV_ICON) } catch (e) { /* best effort */ }
  }
  // After logger.init: this one logs whether it took, and a first dev run on a
  // fresh machine is exactly when that line is worth having in main.log.
  ensureDevToastName()
  registerProtocol()
  // Started BY a join link (Windows / Linux): createWindow's first load
  // carries it.
  const first = deepLinkFromArgv(process.argv)
  if (first) openDeepLink(first)
  createWindow()
  startUpdateChecks()
  startPresence()
  // The page's raster lives in the GPU process: when it dies (a driver reset,
  // the laptop's dGPU switched off or on) Chromium starts another, and panes
  // with no new output can stay blank. Logged — so a "white panes" report can
  // be matched against main.log — and answered with a repaint.
  app.on('child-process-gone', (_e, details) => {
    if (!details || details.type !== 'GPU') return
    console.error('[mindflock] GPU process gone (' + details.reason + ', exit ' +
      details.exitCode + ') — repainting')
    setTimeout(scheduleRepaint, 500)
  })
  // Waking from sleep or unlocking: the same lost-surface case, no window event.
  powerMonitor.on('resume', scheduleRepaint)
  powerMonitor.on('unlock-screen', scheduleRepaint)
  try {
    const { screen } = require('electron')
    screen.on('display-metrics-changed', scheduleRepaint)
    screen.on('display-added', scheduleRepaint)
    screen.on('display-removed', scheduleRepaint)
    // A pop-out on the display that went away comes back onto the primary one.
    // A beat later: the OS moves windows itself first, and only one it left
    // off-screen needs it.
    screen.on('display-removed', () => setTimeout(rescuePopouts, 300))
  } catch (e) { /* no screen module: nothing to watch */ }
})
// Quitting (Cmd+Q, an update's restart): the pop-outs close with the app
// and stay in the saved list, so they reopen at the next launch.
app.on('before-quit', () => popouts.keepAll())
app.on('window-all-closed', () => app.quit())
// Native Windows: the server this app started goes with it (its whole tree,
// forcibly — there are no signals to ask nicely with). Sessions live on in
// the session host, which the server only started; a server the user started
// themselves is never ours to stop.
app.on('will-quit', () => {
  // The tray icon goes now (Windows otherwise leaves a ghost until hovered);
  // the keep-awake hold is let go.
  if (presence) presence.stop()
  if (!WIN_NATIVE || !ownedServer || !ownedServer.pid) return
  try { spawnSync('taskkill', eng.taskkillArgs(ownedServer.pid), { windowsHide: true, timeout: 10000 }) } catch (e) {}
  ownedServer = null
})
app.on('activate', () => { if (!win) createWindow() })
