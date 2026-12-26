'use strict'
// Bridges the title-bar buttons to the main process. contextIsolation is on, so
// the renderer only sees this narrow, safe surface (no Node).
const { contextBridge, ipcRenderer, clipboard } = require('electron')

// Shell identity: lets the (server-served, hence shared) frontend know it is
// running inside the isolated dev shell, so the UI can label itself
// "MindFlock-DEV". Undefined in a plain browser or the prod shell → the UI
// shows the normal wordmark.
contextBridge.exposeInMainWorld('mfshell', {
  // main forwards '--mindflock-dev' via webPreferences.additionalArguments
  // whenever dev mode is on (from either the env var or the CLI flag), so a
  // single argv check here covers both launch styles.
  dev: process.argv.includes('--mindflock-dev') || process.env.MINDFLOCK_DEV === '1',
  // 'win32' | 'linux' | 'darwin'. The window frame is the renderer's to draw
  // (SPEC §5.1.1, frontend/src/lib/platform.ts): on win32/linux it draws
  // – □ ✕ at the upper bar's right end; on darwin the system's traffic lights
  // sit top-left and the bar keeps them room; key hints follow it too (⌘ ⌥ ⇧
  // on darwin). Settings uses it for the uninstall wording. Undefined in a
  // plain browser → no window buttons, no uninstall control.
  platform: process.platform,
  // True when the OS draws this window's controls itself and they sit TOP-LEFT
  // (macOS traffic lights, via titleBarStyle:'hidden' in main.js) — so the top
  // bar must leave room for them and mirror its own cluster to the right.
  //
  // A capability flag rather than a platform check on purpose: the frontend
  // ships in the engine, the shell ships as the desktop app, and they update
  // independently. An older shell still injects its own – □ ✕ top-RIGHT, where
  // a platform-keyed UI would have moved the logo/theme/bell on top of them.
  // Undefined there, so that build keeps the layout it was built for.
  nativeTitleBar: process.platform === 'darwin',
  // Reveal a file in the OS file manager (Finder / Explorer), highlighted.
  // Settings → System logs uses this to jump straight to a log file. Resolves
  // { ok } so the UI can fall back to copying the path if it can't open.
  showItem: (p) => ipcRenderer.invoke('shell:show-item', String(p == null ? '' : p)),
})

// App lifecycle from the UI: the in-app "Uninstall MindFlock" control
// (Settings → Advanced) invokes this. main runs the engine teardown and, on
// mac/Linux, removes the shell and quits; on Windows it routes to Add/Remove
// Programs (whose customUnInstall clears the engine).
contextBridge.exposeInMainWorld('mfapp', {
  uninstall: () => ipcRenderer.invoke('app:uninstall'),
})

// The window buttons the renderer draws (frontend/src/components/
// WindowControls.tsx) press through these.
contextBridge.exposeInMainWorld('winctl', {
  minimize: () => ipcRenderer.send('win:minimize'),
  toggleMaximize: () => ipcRenderer.send('win:toggle-maximize'),
  close: () => ipcRenderer.send('win:close'),
  // Current maximized state, for the first paint: a window that opens
  // maximized (restored from the last launch) sends no change.
  isMaximized: () => ipcRenderer.invoke('win:is-maximized'),
  // This window as a PNG data URL ('' when it can't): Help › Report a problem.
  capture: () => ipcRenderer.invoke('win:capture'),
  // Maximize ↔ Restore. Returns an unsubscribe so a React effect can clean up.
  onMaximizedChanged: (cb) => {
    const h = (_e, isMax) => cb(isMax)
    ipcRenderer.on('maximized-changed', h)
    return () => ipcRenderer.removeListener('maximized-changed', h)
  },
  // Current fullscreen state, for the initial paint — the event below only
  // carries transitions, and a window launched/reloaded already fullscreen sees
  // none of them.
  isFullScreen: () => ipcRenderer.invoke('win:is-fullscreen'),
  // macOS only in practice: the traffic lights disappear in fullscreen, so the
  // top bar stops reserving space for them. Returns an unsubscribe so a React
  // effect can clean up.
  onFullScreenChanged: (cb) => {
    const h = (_e, isFull) => cb(isFull)
    ipcRenderer.on('fullscreen-changed', h)
    return () => ipcRenderer.removeListener('fullscreen-changed', h)
  },
})

// Pop-out windows (frontend/src/lib/popout.ts `WinBridge`): a session, or a
// whole view (the Sky, To-do), in a window of its own. main owns the truth — which title is in which window,
// where each sits (restored at the next launch) — and pushes the full list of
// popped-out titles to every window after each open, close or rename.
contextBridge.exposeInMainWorld('mfwin', {
  // This shell opens whole views too (the Sky, To-do: `title` is then the
  // page's view key, popout.ts viewKey). A shell without it would open a
  // view's key as a session that does not exist, so the page asks first.
  views: true,
  // { title, x?, y?, width?, height? }: x/y the screen point for its top-left
  // (CSS px, event.screenX/Y). Focuses the pop-out when there is one already.
  open: (o) => {
    const r = o && typeof o === 'object' ? o : {}
    const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined)
    return ipcRenderer.invoke('win:popout-open', {
      title: String(r.title == null ? '' : r.title),
      x: num(r.x),
      y: num(r.y),
      width: num(r.width),
      height: num(r.height),
    })
  },
  focus: (title) => ipcRenderer.invoke('win:popout-focus', String(title == null ? '' : title)),
  // Docked back: closes it and forgets its saved place.
  close: (title) => ipcRenderer.invoke('win:popout-close', String(title == null ? '' : title)),
  rename: (from, to) => ipcRenderer.invoke('win:popout-rename',
    String(from == null ? '' : from), String(to == null ? '' : to)),
  list: () => ipcRenderer.invoke('win:popout-list'),
  onChanged: (cb) => {
    const h = (_e, titles) => cb(Array.isArray(titles) ? titles.map(String) : [])
    ipcRenderer.on('win:popouts', h)
    return () => ipcRenderer.removeListener('win:popouts', h)
  },
  focusMain: () => ipcRenderer.invoke('win:focus-main'),
})

// Offline-page diagnostics: lets offline.html explain WHY the UI can't load
// (WSL down vs mindflock not installed vs server booting) and offer a
// one-click WSL restart instead of telling the user to run shell commands.
// It also drives the one-click engine install. Note that installState() is
// POLLED rather than pushed: the main process owns the installer's output
// buffer, because an install outlives any single render of this page and
// anything held in the renderer would go with it.
contextBridge.exposeInMainWorld('mfdiag', {
  get: () => ipcRenderer.invoke('diag:get'),
  restartWsl: () => ipcRenderer.invoke('diag:restart-wsl'),
  install: () => ipcRenderer.invoke('install:start'),
  installState: () => ipcRenderer.invoke('install:state'),
  // The page's other buttons, by name: 'retry-start' (respawn a server that
  // died on boot), 'copy-diagnostics', 'brew-install' / 'brew-skip' (the
  // macOS needs-homebrew step), 'retry-load' (the server-error page's Retry,
  // in the main window or a pop-out: load that window's page now). Main
  // validates the name.
  action: (name) => ipcRenderer.invoke('diag:action', String(name == null ? '' : name)),
})

// Update bridge: the injected bottom-right toast (see UPDATE_JS in main.js)
// uses this to learn about a newer release, open the download page, or skip a
// version. `get()` pulls the current state (covers a push that fired before
// this page's listener existed); `onAvailable` receives later pushes.
contextBridge.exposeInMainWorld('mfupdate', {
  get: () => ipcRenderer.invoke('update:get'),
  onAvailable: (cb) => ipcRenderer.on('update:available', (_e, info) => cb(info)),
  openDownload: (url) => ipcRenderer.send('update:open', url),
  skip: (version) => ipcRenderer.send('update:skip', version),
  // One click: update the engine (if it's a release install and behind), then
  // install the already-downloaded app update and relaunch. `state()` is polled
  // for progress — { app: {state, version, percent, error}, run: {state, step, message} }.
  install: () => ipcRenderer.invoke('update:install'),
  state: () => ipcRenderer.invoke('update:state'),
  // The automatic-updates switch: on -> update mode auto; off -> ask (an
  // explicit off stays off). main also sets it on the server
  // (POST /api/update/mode); resolves to { autoUpdate, mode }. get() and
  // mfengine.updateInfo() carry the current `mode` (auto | ask | off).
  setAuto: (on) => ipcRenderer.invoke('update:set-auto', !!on),
  // The "Updated to X" note after an update, handed out ONCE (null after).
  done: () => ipcRenderer.invoke('update:done'),
  onDone: (cb) => ipcRenderer.on('update:done-ready', () => cb()),
})

// Engine-drift bridge: the shell pins the engine to its own version at install
// time but only installs when the engine is missing, so app-only updates leave
// an old engine running (and `curl install.sh | sh` can leave a newer one).
// `install()` re-runs the pinned installer; `installState()` is polled for its
// output, for the same reason mfdiag polls — the install outlives the page.
contextBridge.exposeInMainWorld('mfengine', {
  get: () => ipcRenderer.invoke('engine:get'),
  onNotice: (cb) => ipcRenderer.on('engine:notice', (_e, info) => cb(info)),
  install: () => ipcRenderer.invoke('engine:install'),
  installState: () => ipcRenderer.invoke('engine:install-state'),
  dismiss: () => ipcRenderer.send('engine:dismiss'),
  // { available, current, latest } — Settings → Advanced polls this to show an
  // "update engine" control when the installed engine is behind the latest
  // released one.
  updateInfo: () => ipcRenderer.invoke('engine:update-info'),
  // Called by the drift toast once an engine update finishes: stop the old
  // server, respawn the new one, and reconnect — so the update self-completes
  // instead of asking the user to quit and reopen.
  restart: () => ipcRenderer.invoke('engine:restart'),
})

// OS notifications (frontend/src/lib/desktopNotify.ts): show() raises one
// from the main process (only while no MindFlock window is focused); onClick()
// hears which screen a clicked one is about ("devices" | "peer" | "update" |
// "session:<title>", a session asking you something) — main has already
// brought the window forward. Returns an unsubscribe.
contextBridge.exposeInMainWorld('mfnotify', {
  show: (o) =>
    ipcRenderer.invoke('notify:show', {
      title: String((o && o.title) || ''),
      body: String((o && o.body) || ''),
      target: String((o && o.target) || ''),
      version: String((o && o.version) || ''),
    }),
  onClick: (cb) => {
    const h = (_e, target) => cb(String(target || ''))
    ipcRenderer.on('notify:click', h)
    return () => ipcRenderer.removeListener('notify:click', h)
  },
})

// Keep the computer awake while agents work (electron/tray.js; the tray menu
// has the same choice). For a Settings switch in the page: get() -> { mode:
// 'plugged' | 'always' | 'off', holding, why, working, ok, needs } or null
// before the tray started; set(mode) saves the choice and answers the same.
contextBridge.exposeInMainWorld('mfawake', {
  get: () => ipcRenderer.invoke('awake:get'),
  set: (mode) => ipcRenderer.invoke('awake:set', String(mode == null ? '' : mode)),
})

// Native clipboard bridge. Electron blocks navigator.clipboard.readText() in
// the renderer by default, so terminal right-click paste reads/writes through
// this instead (the web build falls back to navigator.clipboard).
contextBridge.exposeInMainWorld('mfclip', {
  readText: () => clipboard.readText(),
  writeText: (t) => clipboard.writeText(String(t == null ? '' : t)),
  // Clipboard image as base64 PNG ('' = no image) — powers ctrl+V image paste
  // in terminal panes (navigator.clipboard.read() is blocked like readText).
  readImagePNG: () => {
    const img = clipboard.readImage()
    return img.isEmpty() ? '' : img.toPNG().toString('base64')
  },
})
