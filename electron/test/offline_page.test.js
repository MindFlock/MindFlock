'use strict'
// The offline page can't run here (no Electron, no display), so pin what CAN
// be checked: its script parses, every state it switches between has a
// section, and the main-process contract it relies on is still there.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const root = path.join(__dirname, '..')
const html = fs.readFileSync(path.join(root, 'offline.html'), 'utf8')
const mainJs = fs.readFileSync(path.join(root, 'main.js'), 'utf8')
const preloadJs = fs.readFileSync(path.join(root, 'preload.js'), 'utf8')

function pageScript() {
  const m = /<script>([\s\S]*?)<\/script>/.exec(html)
  assert.ok(m, 'offline.html has one inline <script>')
  return m[1]
}

test("offline.html's script is valid JavaScript", () => {
  // Compiling without running is the same check `node --check` makes.
  assert.doesNotThrow(() => new vm.Script(pageScript(), { filename: 'offline.html' }))
})

test('every state the page switches between has a matching <section id="s-…">', () => {
  const m = /var sections = \[([\s\S]*?)\]/.exec(pageScript())
  assert.ok(m, 'sections list found')
  const states = Array.from(m[1].matchAll(/'([a-z-]+)'/g), (x) => x[1])
  assert.ok(states.includes('starting') && states.includes('failed-to-start')
    && states.includes('needs-homebrew') && states.includes('not-installed'))
  for (const s of states) {
    assert.ok(html.includes('id="s-' + s + '"'), 'missing <section id="s-' + s + '">')
  }
})

test('the page only uses bridge calls preload exposes, and main handles each action', () => {
  const script = pageScript()
  const used = new Set(Array.from(script.matchAll(/mfdiag\.([a-zA-Z]+)\(/g), (x) => x[1]))
  const bridge = /exposeInMainWorld\('mfdiag',\s*\{([\s\S]*?)\n\}\)/.exec(preloadJs)
  assert.ok(bridge, 'mfdiag bridge in preload.js')
  const exposed = new Set(Array.from(bridge[1].matchAll(/^\s*([a-zA-Z]+):/gm), (x) => x[1]))
  for (const name of used) assert.ok(exposed.has(name), 'preload exposes mfdiag.' + name)

  // Action names reach main two ways: inline `mfdiag.action('x')` and the
  // second argument of wireQuiet('button-id', 'x', …).
  const actions = new Set([
    ...Array.from(script.matchAll(/action\('([a-z-]+)'\)/g), (x) => x[1]),
    ...Array.from(script.matchAll(/wireQuiet\('[a-z-]+', '([a-z-]+)'/g), (x) => x[1]),
  ])
  assert.ok(actions.has('retry-start') && actions.has('copy-diagnostics')
    && actions.has('brew-install') && actions.has('brew-skip'))
  for (const a of actions) assert.ok(mainJs.includes("case '" + a + "':"), 'main.js handles ' + a)
})

test('the install one-liner is pinned everywhere (no /main/install.sh literal left)', () => {
  assert.ok(!mainJs.includes('/main/install.sh'), 'main.js must build the curl from INSTALL_REF')
  assert.ok(mainJs.includes('fl.installCommand(INSTALL_REF)'))
})

test('the first-run hand-off is ?setup=1 behind the first-launch marker', () => {
  assert.ok(mainJs.includes("fl.setupQuery(firstRunDeps, isFirstLaunchDone())"))
  assert.ok(!/searchParams\.set\('setup', 'install'\)/.test(mainJs))
  assert.ok(mainJs.includes("'first-launch.json'"))
})

// The not-installed state is the first run's step 1 (SPEC §10.1). It used to
// carry a macOS Gatekeeper note, dropped with T-081: the note sat inside an
// app macOS had already let open, so it never helped anyone get there.
test('the not-installed state is the first run step 1, with the consent line above Continue', () => {
  const start = html.indexOf('<section id="s-not-installed"')
  const body = html.slice(start, html.indexOf('</section>', start))
  assert.ok(body.includes('Welcome to your flock'))
  assert.ok(body.includes('Who does the work?'))
  const consent = body.indexOf('It installs into your home folder and may ask for your password once.')
  const cont = body.indexOf('id="do-install"')
  assert.ok(consent > 0 && cont > consent, 'the consent line sits right above Continue')
  assert.ok(!html.includes('ni-gatekeeper'))
})

test('a broken engine has its own screen with the reinstall button, ahead of a failed transcript', () => {
  const script = pageScript()
  assert.ok(html.includes('id="s-engine-broken"') && html.includes('id="do-repair"'))
  assert.match(script, /wire\('do-repair', function \(\) \{ return window\.mfdiag\.install\(\) \}\)/)
  assert.match(script, /if \(inst\.state === 'running' \|\| \(inst\.state === 'failed' && !broken\)\) return showInstall\(inst\)/)
  assert.match(script, /'broken-detail'\)\.textContent/)
})

// A fake DOM just big enough for the page script: every element by id, text
// only through textContent (the page must never set innerHTML).
function runPage(search, mfdiag) {
  const els = new Map()
  const el = (id) => {
    if (!els.has(id)) {
      els.set(id, {
        id, hidden: false, textContent: '', disabled: false, scrollTop: 0, clientHeight: 0, scrollHeight: 0,
        listeners: {},
        addEventListener(ev, fn) { this.listeners[ev] = fn },
        set innerHTML(_v) { throw new Error('innerHTML used on #' + id) },
      })
    }
    return els.get(id)
  }
  const intervals = []
  const calls = []
  const bridge = mfdiag || {
    get: () => { calls.push('get'); return Promise.resolve({ state: 'starting' }) },
    installState: () => { calls.push('installState'); return Promise.resolve({ state: 'idle' }) },
    action: (name) => { calls.push('action:' + name); return Promise.resolve({ ok: true }) },
    install: () => Promise.resolve(),
    restartWsl: () => Promise.resolve(),
  }
  const ctx = {
    document: { getElementById: el, querySelectorAll: () => [] },
    location: { search },
    URLSearchParams,
    navigator: { platform: 'Linux' },
    setInterval: (fn, ms) => { intervals.push(ms) },
    setTimeout: () => 0,
    clearTimeout: () => {},
    Promise,
  }
  ctx.window = { mfdiag: bridge, mfshell: { platform: 'linux' } }
  vm.runInNewContext(pageScript(), ctx)
  return { el, intervals, calls }
}

test('?error=… shows the server-error state, as text, and never starts the probe poll', () => {
  const said = '<img src=x onerror=alert(1)> Traceback (most recent call last)'
  const q = new URLSearchParams({ error: '500', text: 'Internal Server Error', port: '8765', said,
    log: '~/.mindflock/desktop-server.log (inside WSL)' })
  const { el, intervals, calls } = runPage('?' + q.toString())
  assert.equal(el('s-server-error').hidden, false)
  for (const s of ['checking', 'starting', 'failed-to-start', 'not-installed']) {
    assert.equal(el('s-' + s).hidden, true, s + ' hidden')
  }
  assert.equal(el('se-status').textContent, '500 Internal Server Error')
  assert.equal(el('se-port').textContent, '8765')
  assert.equal(el('se-said').textContent, said)
  assert.equal(el('se-said').hidden, false)
  assert.equal(el('se-log').textContent, '~/.mindflock/desktop-server.log (inside WSL)')
  assert.deepEqual(intervals, [], 'no diag polling in the server-error state')
  assert.deepEqual(calls, [])
  // Retry asks main to load the page now; the probe-driven states stay away.
  el('se-retry').listeners.click()
  assert.deepEqual(calls, ['action:retry-load'])
})

test('a bare error with nothing said hides the excerpt box', () => {
  const { el } = runPage('?error=502&text=Bad%20Gateway')
  assert.equal(el('se-status').textContent, '502 Bad Gateway')
  assert.equal(el('se-said').hidden, true)
  assert.equal(el('se-said-cap').hidden, true)
})

test('without ?error the page polls the probe as before', async () => {
  const { el, intervals, calls } = runPage('')
  assert.deepEqual(intervals, [2000])
  assert.ok(calls.includes('get'))
  await new Promise((r) => setImmediate(r))
  assert.equal(el('s-starting').hidden, false)
  assert.equal(el('s-server-error').hidden, true)
})
