'use strict'
// The window's own keys and the application menu, as plain data so
// electron/test/keys.test.js checks them without Electron (main.js is not
// requirable outside it):
//
//   windowKey(input, o)  what a keyDown in a window does: 'fullscreen' (F11;
//                        ⌃⌘F on macOS), 'logs' (Ctrl/⌘+Shift+O), 'reload'
//                        (Ctrl/⌘+Shift+R: the app again, escaping the
//                        offline page), 'devtools' (Ctrl/⌘+Shift+I, an
//                        unpackaged dev run only), 'zoom-in' / 'zoom-out' /
//                        'zoom-reset' (Ctrl/⌘ with = or +, -, 0, by the
//                        physical key), or null: the page keeps it (plain
//                        Ctrl+R, Ctrl+W, every other key).
//   zoomLevel(level, a)  the zoom level after a zoom action: half steps,
//                        from -3 to 5, 0 = 100 %.
//   appMenu(platform)    the application menu's template: macOS keeps the
//                        app, Edit and Window menus (Cmd+C/V/Q only work
//                        through menu roles there); elsewhere none, so no
//                        default menu brings devtools (Ctrl+Shift+I, F12) or
//                        a reload on Ctrl+R that would take reverse search
//                        from the terminal panes.

const ZOOM_STEP = 0.5
const ZOOM_MIN = -3
const ZOOM_MAX = 5

function windowKey (input, o) {
  if (!input || input.type !== 'keyDown') return null
  const platform = (o && o.platform) || process.platform
  const key = String(input.key || '')
  // F11 carries no modifier: checked before the modifier gate.
  const fsMac = platform === 'darwin' && input.control && input.meta && (key === 'f' || key === 'F')
  if (key === 'F11' || fsMac) return 'fullscreen'
  if (!(input.control || input.meta)) return null
  if (input.shift && (key === 'O' || key === 'o')) return 'logs'
  if (input.shift && (key === 'R' || key === 'r')) return 'reload'
  if (input.shift && (key === 'I' || key === 'i')) return o && o.packaged ? null : 'devtools'
  const code = String(input.code || '')
  if (code === 'Equal' || code === 'NumpadAdd') return 'zoom-in'
  if (code === 'Minus' || code === 'NumpadSubtract') return 'zoom-out'
  if (code === 'Digit0' || code === 'Numpad0') return 'zoom-reset'
  return null
}

function zoomLevel (level, action) {
  const at = Number.isFinite(level) ? level : 0
  if (action === 'zoom-in') return Math.min(at + ZOOM_STEP, ZOOM_MAX)
  if (action === 'zoom-out') return Math.max(at - ZOOM_STEP, ZOOM_MIN)
  if (action === 'zoom-reset') return 0
  return at
}

function appMenu (platform) {
  if (platform === 'darwin') return [{ role: 'appMenu' }, { role: 'editMenu' }, { role: 'windowMenu' }]
  return null
}

module.exports = { windowKey, zoomLevel, appMenu, ZOOM_STEP, ZOOM_MIN, ZOOM_MAX }
