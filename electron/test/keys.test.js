'use strict'
// `node --test electron/test` — the window's keys and the application menu
// (keys.js, used by main.js's before-input-event and app.whenReady): F11
// and ⌃⌘F, zoom by the physical key, Ctrl/⌘+Shift+R, the logs folder,
// devtools only unpackaged; the menu macOS keeps and the none elsewhere.
// No window is opened: keys.js is plain data.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const keys = require('../keys')

const down = (o) => Object.assign({ type: 'keyDown', key: '', code: '', control: false, meta: false, shift: false, alt: false }, o)
const win = { platform: 'win32', packaged: true }
const mac = { platform: 'darwin', packaged: true }

test('F11 toggles full screen everywhere; ⌃⌘F on macOS only', () => {
  assert.equal(keys.windowKey(down({ key: 'F11' }), win), 'fullscreen')
  assert.equal(keys.windowKey(down({ key: 'F11' }), mac), 'fullscreen')
  assert.equal(keys.windowKey(down({ key: 'f', control: true, meta: true }), mac), 'fullscreen')
  assert.equal(keys.windowKey(down({ key: 'f', control: true, meta: true }), win), null)
  // Only on the key going down.
  assert.equal(keys.windowKey(down({ type: 'keyUp', key: 'F11' }), win), null)
})

test('zoom: Ctrl/⌘ with = or +, - and 0, by the physical key, in half steps from -3 to 5', () => {
  for (const o of [win, mac]) {
    const mod = o.platform === 'darwin' ? { meta: true } : { control: true }
    assert.equal(keys.windowKey(down({ ...mod, key: '=', code: 'Equal' }), o), 'zoom-in')
    // Ctrl++ is Ctrl+Shift+= on most layouts: the same key, the same zoom.
    assert.equal(keys.windowKey(down({ ...mod, shift: true, key: '+', code: 'Equal' }), o), 'zoom-in')
    assert.equal(keys.windowKey(down({ ...mod, key: '+', code: 'NumpadAdd' }), o), 'zoom-in')
    assert.equal(keys.windowKey(down({ ...mod, key: '-', code: 'Minus' }), o), 'zoom-out')
    assert.equal(keys.windowKey(down({ ...mod, key: '-', code: 'NumpadSubtract' }), o), 'zoom-out')
    assert.equal(keys.windowKey(down({ ...mod, key: '0', code: 'Digit0' }), o), 'zoom-reset')
    assert.equal(keys.windowKey(down({ ...mod, key: '0', code: 'Numpad0' }), o), 'zoom-reset')
  }
  // Without the modifier the keys are the page's (typing in a terminal).
  assert.equal(keys.windowKey(down({ key: '=', code: 'Equal' }), win), null)
  assert.equal(keys.zoomLevel(0, 'zoom-in'), 0.5)
  assert.equal(keys.zoomLevel(5, 'zoom-in'), 5)
  assert.equal(keys.zoomLevel(-2.5, 'zoom-out'), -3)
  assert.equal(keys.zoomLevel(-3, 'zoom-out'), -3)
  assert.equal(keys.zoomLevel(3, 'zoom-reset'), 0)
})

test('Ctrl/⌘+Shift+R reloads the app; plain Ctrl+R and Ctrl+W stay the page\'s', () => {
  assert.equal(keys.windowKey(down({ control: true, shift: true, key: 'R' }), win), 'reload')
  assert.equal(keys.windowKey(down({ meta: true, shift: true, key: 'r' }), mac), 'reload')
  assert.equal(keys.windowKey(down({ control: true, key: 'r' }), win), null)
  assert.equal(keys.windowKey(down({ control: true, key: 'w' }), win), null)
  assert.equal(keys.windowKey(down({ control: true, shift: true, key: 'O' }), win), 'logs')
  // Ctrl+Shift+L is the page's theme key, not the shell's.
  assert.equal(keys.windowKey(down({ control: true, shift: true, key: 'L' }), win), null)
})

test('devtools: Ctrl+Shift+I in an unpackaged dev run only', () => {
  assert.equal(keys.windowKey(down({ control: true, shift: true, key: 'I' }), win), null)
  assert.equal(keys.windowKey(down({ control: true, shift: true, key: 'I' }), { platform: 'win32', packaged: false }), 'devtools')
})

test('the menu: macOS keeps app, Edit and Window (Cmd+C/V/Q); elsewhere none, so no default reload or devtools', () => {
  assert.deepEqual(keys.appMenu('darwin'), [{ role: 'appMenu' }, { role: 'editMenu' }, { role: 'windowMenu' }])
  assert.equal(keys.appMenu('win32'), null)
  assert.equal(keys.appMenu('linux'), null)
  const roles = JSON.stringify(keys.appMenu('darwin'))
  assert.ok(!/reload|toggleDevTools|viewMenu/.test(roles))
})

test('main.js does what keys.js says, and ships it', () => {
  const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8')
  assert.ok(main.includes("const act = keys.windowKey(input, { platform: process.platform, packaged: app.isPackaged })"))
  assert.ok(main.includes("if (act === 'fullscreen') w.setFullScreen(!w.isFullScreen())"))
  assert.ok(main.includes("else if (act === 'reload') ctx.load()"))
  assert.ok(main.includes('else wc.setZoomLevel(keys.zoomLevel(wc.getZoomLevel(), act))'))
  assert.ok(main.includes('Menu.setApplicationMenu(menu ? Menu.buildFromTemplate(menu) : null)'))
  const pkg = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'package.json'), 'utf8'))
  assert.ok(pkg.build.files.includes('keys.js'))
})
