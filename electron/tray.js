'use strict'
// The desktop app's OS-level presence — the Electron half of presence.js:
//
//   * a tray / menu-bar icon: the app tile when quiet, a gold dot when a
//     session needs you; tooltip "N sessions need you", N the same Needs
//     you count as the badge and the page (GET /api/decisions); its menu
//     lists the sessions asking (a click opens the window on one), Keep this
//     computer awake (Settings' words), Open and Quit;
//   * keep awake: powerSaveBlocker 'prevent-app-suspension' (the system stays
//     up, the display may still sleep) while a session on this machine is
//     working, let go a settle time after the last one (presence.awakeStep);
//   * the needs-you count on the dock (macOS), the launcher (Linux, where
//     the desktop supports it) or as a taskbar overlay (Windows).
//
// It learns everything from GET /api/instances — the list every client polls
// (the server serves its tick snapshot, so one more reader costs nothing) —
// every POLL_MS while the server answers, every POLL_DOWN_MS while it doesn't.
// Never on the startup path: the first look is a few seconds after start,
// and a server that is down or restarting only makes the icon plain.
//
// Every Electron object and the HTTP read come in through `deps`, so
// electron/test/presence.test.js drives this with fakes.

const path = require('path')
const pr = require('./presence')

const FIRST_LOOK_MS = 3000
const SOON_MS = 400
// A refused read (the access-token gate) re-reads the token at most this often:
// on Windows reading it runs a shell inside WSL.
const TOKEN_RETRY_MS = 5 * 60 * 1000

function createPresence (deps) {
  const { Tray, Menu, nativeImage, powerSaveBlocker, powerMonitor, app } = deps.electron
  const platform = deps.platform || process.platform
  const name = deps.name || 'MindFlock'
  const iconDir = deps.iconDir || path.join(__dirname, 'tray')
  const timers = deps.timers || { setTimeout, clearTimeout }
  const now = deps.now || (() => Date.now())
  const log = deps.log || ((...a) => console.log('[mindflock]', ...a))
  const fs = deps.fs || require('fs')

  let tray = null
  let timer = null
  let ticking = false
  let stopped = false
  let token = ''
  let tokenReadAt = 0
  let lastNeeds = null          // the last poll's needs (steady() needs two)
  let shown = []                // what the tray says needs you now
  let summary = { ok: false, working: 0, needs: [] }
  let awake = { holding: false, lastWorkAt: 0, why: 'idle' }
  let blockerId = null
  let mode = readMode()
  let painted = { icon: '', tooltip: '', menu: '' }
  let badge = { n: -1, win: null }
  // THE Needs you count (GET /api/decisions `count`, T-173): the badge
  // prints it; null = a server without it, then the sessions shown.
  let oneCount = null
  const images = new Map()

  // --- the setting (keep-awake.json in userData) ------------------------------

  function readMode () {
    let stored = {}
    try { stored = pr.readAwakeFile(fs.readFileSync(deps.settingsFile, 'utf8')) } catch (e) {}
    return pr.awakeMode(stored, platform)
  }

  function setMode (m) {
    if (!pr.AWAKE_MODES.includes(m)) return getMode()
    mode = pr.awakeMode(m, platform)
    try {
      fs.writeFileSync(deps.settingsFile, JSON.stringify({ mode }, null, 2))
    } catch (e) { log('keep-awake: could not save the choice:', e && e.message) }
    log('keep-awake: set to', mode)
    applyAwake()
    paint()
    return mode
  }

  function getMode () { return mode }

  // --- keep awake ---------------------------------------------------------------

  function onBattery () {
    if (!pr.powerKnown(platform)) return false
    try { return !!powerMonitor.isOnBatteryPower() } catch (e) { return false }
  }

  function applyAwake () {
    const was = awake.holding
    awake = pr.awakeStep(awake, { now: now(), working: summary.working, mode, onBattery: onBattery(), platform })
    if (awake.holding && blockerId === null) {
      try {
        blockerId = powerSaveBlocker.start('prevent-app-suspension')
        log('keep-awake: holding the computer awake (' + summary.working + ' working)')
      } catch (e) { log('keep-awake: could not hold:', e && e.message) }
    } else if (!awake.holding && blockerId !== null) {
      try { if (powerSaveBlocker.isStarted(blockerId)) powerSaveBlocker.stop(blockerId) } catch (e) {}
      blockerId = null
      log('keep-awake: let go (' + awake.why + ')')
    }
    return was !== awake.holding
  }

  // --- the tray -----------------------------------------------------------------

  function image (file) {
    if (images.has(file)) return images.get(file)
    let img = null
    try {
      img = nativeImage.createFromPath(path.join(iconDir, file))
      if (img && img.isEmpty && img.isEmpty()) img = null
      if (img && platform === 'darwin' && img.setTemplateImage) img.setTemplateImage(true)
    } catch (e) { img = null }
    images.set(file, img)
    return img
  }

  function buildMenu (model) {
    return Menu.buildFromTemplate(model.map((it) => {
      switch (it.kind) {
        case 'separator': return { type: 'separator' }
        case 'label': return { label: it.label, enabled: false }
        case 'session': return { label: it.label, click: () => deps.focusSession(it.title) }
        case 'open': return { label: it.label, click: () => deps.openApp() }
        case 'quit': return { label: it.label, click: () => deps.quit() }
        case 'awake': return {
          label: it.label,
          submenu: it.choices.map((c) => ({
            label: c.label, type: 'radio', checked: c.checked, click: () => setMode(c.mode),
          })),
        }
        default: return { type: 'separator' }
      }
    }))
  }

  function ensureTray () {
    if (tray || stopped) return tray
    const img = image(pr.trayIconName(platform, false))
    if (!img) { log('tray: no icon image — no tray'); return null }
    try {
      tray = new Tray(img)
    } catch (e) {
      // A Linux desktop with no status area: everything else still works.
      log('tray: not available here:', e && e.message)
      tray = null
      return null
    }
    // Windows: a left click opens the window; the menu is the right click.
    // macOS and Linux open the menu on a click.
    if (platform === 'win32') tray.on('click', () => deps.openApp())
    return tray
  }

  function paint () {
    // One number for the dot, the tooltip, the menu and the badge: the
    // server's Needs you count, else (an older server) the asks shown.
    const n = typeof oneCount === 'number' ? oneCount : shown.length
    const t = ensureTray()
    if (t) {
      const icon = pr.trayIconName(platform, n > 0)
      if (icon !== painted.icon) {
        const img = image(icon)
        if (img) { t.setImage(img); painted.icon = icon }
      }
      const tip = pr.tooltip(summary, n, name)
      if (tip !== painted.tooltip) { t.setToolTip(tip); painted.tooltip = tip }
      const model = pr.menuModel({ summary, needs: shown, count: n, mode, platform, awake, name })
      const key = JSON.stringify(model)
      if (key !== painted.menu) { t.setContextMenu(buildMenu(model)); painted.menu = key }
    }
    paintBadge(n)
  }

  // The needs-you count on the dock / launcher (app.setBadgeCount: macOS, and
  // Linux desktops with the LauncherEntry API) or the Windows taskbar overlay.
  function paintBadge (n) {
    if (platform === 'win32') {
      const w = deps.mainWindow()
      if (!w || w.isDestroyed()) { badge = { n: -1, win: null }; return }
      if (badge.n === n && badge.win === w) return
      const file = pr.overlayName(n)
      try {
        w.setOverlayIcon(file ? image(file) : null, n > 0 ? (n === 1 ? '1 session needs you' : n + ' sessions need you') : '')
        badge = { n, win: w }
      } catch (e) { /* no taskbar button yet */ }
      return
    }
    if (badge.n === n) return
    try { app.setBadgeCount(n) } catch (e) {}
    badge = { n, win: null }
  }

  // --- the poll -------------------------------------------------------------------

  async function read () {
    let res = await deps.fetchInstances(token)
    const refused = res && (res.status === 401 || res.status === 403)
    if (refused && now() - tokenReadAt >= TOKEN_RETRY_MS) {
      tokenReadAt = now()
      token = await deps.readToken().catch(() => '')
      if (token) res = await deps.fetchInstances(token)
    }
    return res && res.status === 200 ? res.rows : null
  }

  async function tick () {
    timer = null
    if (ticking || stopped) return
    ticking = true
    let ok = false
    try {
      const rows = await read().catch(() => null)
      summary = pr.summarize(rows)
      ok = summary.ok
      oneCount = ok && deps.fetchCount ? await deps.fetchCount(token).catch(() => null) : null
      shown = ok ? pr.steady(lastNeeds, summary.needs) : []
      lastNeeds = ok ? summary.needs : null
      applyAwake()
      paint()
    } catch (e) {
      log('presence: poll failed:', e && e.message)
    } finally {
      ticking = false
      if (!stopped && timer === null) timer = timers.setTimeout(tick, pr.pollDelay(ok))
    }
  }

  // Look again shortly (a notification just went out, the power source
  // changed): the dot and the blocker follow within a second.
  function refreshSoon () {
    if (stopped) return
    if (timer !== null) timers.clearTimeout(timer)
    timer = timers.setTimeout(tick, SOON_MS)
  }

  function start () {
    stopped = false
    ensureTray()
    paint()
    if (pr.powerKnown(platform)) {
      try {
        powerMonitor.on('on-ac', refreshSoon)
        powerMonitor.on('on-battery', refreshSoon)
      } catch (e) {}
    }
    timer = timers.setTimeout(tick, FIRST_LOOK_MS)
  }

  function stop () {
    stopped = true
    if (timer !== null) timers.clearTimeout(timer)
    timer = null
    if (blockerId !== null) {
      try { powerSaveBlocker.stop(blockerId) } catch (e) {}
      blockerId = null
    }
    if (tray) { try { tray.destroy() } catch (e) {} tray = null }
  }

  function state () {
    return { mode, holding: awake.holding, why: awake.why, working: summary.working, ok: summary.ok, needs: shown.slice() }
  }

  return { start, stop, refreshSoon, tick, setMode, getMode, state }
}

module.exports = { createPresence, FIRST_LOOK_MS, SOON_MS, TOKEN_RETRY_MS }
