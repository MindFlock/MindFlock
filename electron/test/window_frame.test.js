'use strict'
// `node --test electron/test` — the window frame (SPEC §5.1.1, T-142). The UI
// draws – □ ✕ itself (frontend/src/components/WindowControls.tsx); the shell
// only keeps a fallback set for pages that bring none (its offline page, a
// pop-out's waiting page, an older engine's UI), hidden wherever the page has
// its own. main.js is not requirable (electron), so its injected script is
// read out of the source, built for a platform and run on a small fake DOM.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const root = path.join(__dirname, '..')
const mainJs = fs.readFileSync(path.join(root, 'main.js'), 'utf8')
const preloadJs = fs.readFileSync(path.join(root, 'preload.js'), 'utf8')

// The body of a `const NAME = \`…\`` template in main.js.
function template (name) {
  const start = mainJs.indexOf('const ' + name + ' = `')
  assert.ok(start >= 0, name)
  const from = mainJs.indexOf('`', start) + 1
  const to = mainJs.indexOf('\n`\n', from)
  assert.ok(to > from, name)
  return mainJs.slice(from, to + 1)
}

// FALLBACK_FRAME_JS as main.js would build it on `platform`.
function frameScript (platform) {
  // eslint-disable-next-line no-new-func
  return new Function('process', 'return `' + template('FALLBACK_FRAME_JS') + '`')({ platform })
}

function fakeDom () {
  const byId = {}
  const mkEl = (tag) => {
    const el = {
      tagName: tag.toUpperCase(),
      children: [],
      attrs: {},
      listeners: {},
      innerHTML: '',
      className: '',
      title: '',
      set id (v) { this._id = v; byId[v] = this },
      get id () { return this._id },
      setAttribute (k, v) { this.attrs[k] = String(v) },
      appendChild (c) { this.children.push(c); return c },
      addEventListener (ev, fn) { this.listeners[ev] = fn },
    }
    return el
  }
  const body = mkEl('body')
  return {
    body,
    document: { body, createElement: mkEl, getElementById: (id) => byId[id] || null },
  }
}

function run (platform, winctl) {
  const dom = fakeDom()
  // eslint-disable-next-line no-new-func
  new Function('window', 'document', frameScript(platform))({ winctl }, dom.document)
  return dom
}

function bridge (over) {
  const calls = []
  const w = {
    calls,
    minimize: () => calls.push('minimize'),
    toggleMaximize: () => calls.push('toggleMaximize'),
    close: () => calls.push('close'),
    isMaximized: () => Promise.resolve(false),
    onMaximizedChanged: (cb) => { w.push = cb; return () => {} },
  }
  return Object.assign(w, over)
}

test('the old overlay is retired: no TITLEBAR_CSS/TITLEBAR_JS, only the fallback', () => {
  assert.ok(!/TITLEBAR_(CSS|JS)/.test(mainJs))
  assert.match(mainJs, /insertCSS\(SCROLLBAR_CSS \+ FALLBACK_FRAME_CSS/)
  assert.match(mainJs, /executeJavaScript\(FALLBACK_FRAME_JS/)
})

test('the fallback hides itself wherever the page draws its own buttons', () => {
  const css = template('FALLBACK_FRAME_CSS')
  assert.match(css, /body:has\(\.mf-winctl-app\) #mf-winctl \{ display: none !important; \}/)
  // The same place and size as the app's: 46 × 38 at the top right.
  assert.match(css, /position: fixed; top: 0; right: 0; height: 38px;/)
  assert.match(css, /width: 46px; height: 38px;/)
  // Close hovers the system's own close red with a white glyph.
  assert.match(css, /\.mf-wbtn\.mf-close:hover \{ background: #c42b1c; color: #fff; \}/)
})

test('Windows and Linux: three labelled buttons that press the window bridge', async () => {
  for (const platform of ['win32', 'linux']) {
    const w = bridge()
    const dom = run(platform, w)
    const bar = dom.document.getElementById('mf-winctl')
    assert.ok(bar, platform)
    assert.equal(bar.attrs['aria-label'], 'Window')
    assert.deepEqual(bar.children.map((b) => b.attrs['aria-label']), ['Minimize', 'Maximize', 'Close'])
    assert.deepEqual(bar.children.map((b) => b.className), ['mf-wbtn mf-min', 'mf-wbtn mf-max', 'mf-wbtn mf-close'])
    for (const b of bar.children) {
      assert.match(b.innerHTML, /^<svg viewBox="0 0 10 10" width="10" height="10"/)
      b.listeners.click({ stopPropagation () {} })
    }
    assert.deepEqual(w.calls, ['minimize', 'toggleMaximize', 'close'])
  }
})

test('Maximize turns into Restore when the window is maximized, and back', async () => {
  const w = bridge({ isMaximized: () => Promise.resolve(true) })
  const dom = run('win32', w)
  const max = dom.document.getElementById('mf-winctl').children[1]
  await new Promise((r) => setImmediate(r))
  assert.equal(max.attrs['aria-label'], 'Restore')
  assert.equal(max.title, 'Restore')
  assert.match(max.innerHTML, /<path d="M2\.5 2\.5V\.5h7v7h-2"\/>/)
  w.push(false)
  assert.equal(max.attrs['aria-label'], 'Maximize')
  assert.match(max.innerHTML, /<rect x="\.5" y="\.5" width="9" height="9"\/>/)
})

test('macOS draws nothing: the traffic lights are the only controls', () => {
  const dom = run('darwin', bridge())
  assert.equal(dom.document.getElementById('mf-winctl'), null)
  assert.equal(dom.body.children.length, 0)
})

test('no window bridge, no buttons (they would press nothing)', () => {
  const dom = run('win32', undefined)
  assert.equal(dom.document.getElementById('mf-winctl'), null)
})

test('an older preload (no isMaximized) still gets the buttons', () => {
  const w = bridge({ isMaximized: undefined, onMaximizedChanged: undefined })
  const dom = run('linux', w)
  assert.equal(dom.document.getElementById('mf-winctl').children.length, 3)
})

test('the preload says the platform and lets the buttons follow maximize', () => {
  const mfshell = preloadJs.split("exposeInMainWorld('mfshell'")[1].split('exposeInMainWorld')[0]
  assert.match(mfshell, /platform: process\.platform,/)
  const winctl = preloadJs.split("exposeInMainWorld('winctl'")[1].split('exposeInMainWorld')[0]
  assert.match(winctl, /isMaximized: \(\) => ipcRenderer\.invoke\('win:is-maximized'\)/)
  // The same handler is removed: a remounted bar never leaks a listener.
  assert.match(winctl, /const h = \(_e, isMax\) => cb\(isMax\)\n {4}ipcRenderer\.on\('maximized-changed', h\)\n {4}return \(\) => ipcRenderer\.removeListener\('maximized-changed', h\)/)
  // Answered for the window that asked.
  const i = mainJs.indexOf("ipcMain.handle('win:is-maximized'")
  assert.ok(i >= 0)
  assert.match(mainJs.slice(i, i + 160), /senderWindow\(e\)[\s\S]*w\.isMaximized\(\)/)
})

test('the window setup is kept: frameless on Windows/Linux, hidden title bar and lights at 13,13 on macOS', () => {
  assert.match(mainJs, /\? \{ titleBarStyle: 'hidden', trafficLightPosition: \{ x: 13, y: 13 \} \}\n\s*: \{ frame: false \}\),/)
})
