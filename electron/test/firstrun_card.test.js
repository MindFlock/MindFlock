'use strict'
// T-081: the engine installs underneath the first run (SPEC §10.1, §10.4).
// On a computer without the engine the offline page is the first run's step
// 1: the first click on an agent tile or Continue starts the install, the
// person keeps choosing while the strip at the card's bottom says how it
// goes, and a failure shows "The install didn't finish" inside the card.
//
// The page runs here against a small fake DOM and a fake mfdiag bridge (no
// Electron, nothing installed); main.js's card helpers are cut out by name
// and run against stubs, as install_waits.test.js does.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const root = path.join(__dirname, '..')
const html = fs.readFileSync(path.join(root, 'offline.html'), 'utf8')
const mainJs = fs.readFileSync(path.join(root, 'main.js'), 'utf8')

// A function's source, from its name to the brace closing its body (the body
// opens at the first ") {" — a destructured parameter has braces too).
function cut (src, name) {
  const start = src.indexOf(name)
  assert.ok(start >= 0, name)
  let depth = 0
  for (let k = src.indexOf(') {', start) + 2; k < src.length; k++) {
    if (src[k] === '{') depth++
    else if (src[k] === '}' && --depth === 0) return src.slice(start, k + 1)
  }
  throw new Error(name)
}

function pageScript () {
  return /<script>([\s\S]*?)<\/script>/.exec(html)[1]
}

// ---- A fake DOM just big enough for the page ------------------------------

function fakeEl (id, hidden) {
  const el = {
    id, hidden: !!hidden, textContent: '', className: '', style: {}, dataset: {},
    attrs: {}, children: [], handlers: {}, disabled: false,
    scrollTop: 0, clientHeight: 0, scrollHeight: 0,
    setAttribute (k, v) { this.attrs[k] = String(v) },
    getAttribute (k) { return k in this.attrs ? this.attrs[k] : null },
    removeAttribute (k) { delete this.attrs[k] },
    appendChild (c) { this.children.push(c); return c },
    addEventListener (ev, fn) { this.handlers[ev] = fn },
    click () { if (this.handlers.click) this.handlers.click({ target: this }) },
  }
  let inner = ''
  Object.defineProperty(el, 'innerHTML', {
    get () { return inner },
    set (v) { inner = String(v); if (v === '') el.children = [] },
  })
  // The stepper's <li>s start with their number's <span>.
  el.firstChild = { innerHTML: '' }
  return el
}

function loadPage ({ diag, inst, platform = 'darwin' }) {
  const els = {}
  for (const m of html.matchAll(/<(\w+)([^>]*?)\sid="([^"]+)"([^>]*)>/g)) {
    const attrs = m[2] + ' ' + m[4]
    els[m[3]] = fakeEl(m[3], /\shidden(\s|$|>)/.test(' ' + attrs + ' '))
  }
  const calls = { install: 0, actions: [] }
  const timer = { fn: null }
  const state = { diag, inst }
  const document = {
    getElementById (id) {
      if (!els[id]) throw new Error('no element #' + id)
      return els[id]
    },
    querySelectorAll: () => [],
    createElement: (tag) => fakeEl('', false),
    addEventListener (ev, fn) { document.handlers[ev] = fn },
    handlers: {},
  }
  const window = {
    mfshell: { platform },
    mfdiag: {
      get: () => Promise.resolve(state.diag),
      installState: () => Promise.resolve(state.inst),
      install: () => { calls.install++; return Promise.resolve({ started: true }) },
      action: (name) => { calls.actions.push(name); return Promise.resolve({ ok: true }) },
      restartWsl: () => Promise.resolve({ ok: true }),
    },
  }
  const ctx = {
    window, document, navigator: { platform: '' }, location: { search: '' }, URLSearchParams,
    setTimeout, clearTimeout, setInterval: (fn) => { timer.fn = fn; return 1 }, Promise, Date, JSON, Math, String, Array,
  }
  vm.createContext(ctx)
  vm.runInContext(pageScript(), ctx)
  const flush = () => new Promise((r) => setImmediate(r)).then(() => new Promise((r) => setImmediate(r)))
  // One poll of main: the page's own 2-second interval, run by hand.
  const poll = async () => {
    assert.ok(timer.fn, 'the page polls main on an interval')
    timer.fn()
    await flush()
  }
  const visible = () => Object.keys(els).filter((k) => k.startsWith('s-') && !els[k].hidden)
  return { els, calls, state, document, flush, poll, visible }
}

const AGENTS = [
  { id: 'claude', name: 'Claude Code', found: false, logo: 'file:///x/claude.svg' },
  { id: 'codex', name: 'Codex', found: true, logo: 'file:///x/codex.svg' },
  { id: 'gemini', name: 'Gemini CLI', found: false, logo: '' },
  { id: 'opencode', name: 'OpenCode', found: false, logo: '' },
]
const NOT_INSTALLED = { state: 'not-installed', platform: 'darwin', engine: 'posix', agents: AGENTS, start: {} }

test('a computer without the engine opens on step 1: welcome, the tiles, no strip yet', async () => {
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle', lines: [] } })
  await p.flush()
  assert.deepEqual(p.visible(), ['s-not-installed'])
  // One question, no stepper: the app opens on Home, with no steps after.
  assert.equal(p.els['fr-stepper'], undefined)
  assert.equal(p.els['fr-strip'].hidden, true, 'nothing installs before the first click')
  const tiles = p.els['fr-tiles'].children
  assert.equal(tiles.length, 4)
  // The one found on this computer stands picked; it says so.
  const picked = tiles.filter((t) => t.attrs['aria-checked'] === 'true')
  assert.deepEqual(picked.map((t) => t.dataset.agent), ['codex'])
  assert.equal(p.els['fr-group'].textContent, 'Found on this computer')
  assert.equal(p.calls.install, 0)
})

test('the first tile click starts the install once; later clicks only change the pick', async () => {
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle', lines: [] } })
  await p.flush()
  const tile = (id) => p.els['fr-tiles'].children.find((t) => t.dataset.agent === id)
  p.els['fr-tiles'].handlers.click({ target: tile('claude') })
  assert.equal(p.calls.install, 1)
  assert.ok(p.calls.actions.includes('firstrun-agent:claude'))
  // The strip shows at once, on the same step: the person keeps choosing.
  assert.equal(p.els['fr-strip'].hidden, false)
  assert.equal(p.els['strip-lead'].textContent, 'Getting MindFlock ready…')
  assert.deepEqual(p.visible(), ['s-not-installed'])

  p.state.inst = { state: 'running', lines: ['=== installing the MindFlock engine (v1.0.0) ==='], waiting: '' }
  await p.flush()
  p.els['fr-tiles'].handlers.click({ target: tile('gemini') })
  await p.flush()
  assert.equal(p.calls.install, 1, 'a running install is never started again')
  assert.ok(p.calls.actions.includes('firstrun-agent:gemini'))
  assert.equal(tile('gemini').attrs['aria-checked'], 'true')
})

test('Continue starts the install and waits for the app, saying Home opens next; Back returns', async () => {
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle', lines: [] } })
  await p.flush()
  p.els['do-install'].click()
  assert.equal(p.calls.install, 1)
  assert.ok(p.calls.actions.includes('firstrun-agent:codex'), 'Continue keeps the tile it stood on')
  assert.ok(p.calls.actions.includes('firstrun-step:2'))
  assert.deepEqual(p.visible(), ['s-fr-project'])
  assert.equal(p.els['fr-strip'].hidden, false)
  // A wait, not a question: no Continue that never turns on, no Skip setup.
  assert.ok(!html.includes('id="fr-next-2"'))
  assert.ok(!html.includes('id="fr-skip-2"'))
  assert.ok(!html.includes('Which project?'))
  assert.ok(html.includes('<h2>Home opens next</h2>'))
  assert.ok(html.includes('Say what you want done there'))
  p.els['fr-back'].click()
  assert.deepEqual(p.visible(), ['s-not-installed'])
  assert.ok(p.calls.actions.includes('firstrun-step:1'))
  assert.equal(p.calls.install, 1)
})

test('Enter continues and Esc skips setup on the step', async () => {
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle', lines: [] } })
  await p.flush()
  const key = (k, target) => p.document.handlers.keydown({ key: k, target: target || { tagName: 'DIV' }, preventDefault () {} })
  key('Enter', { tagName: 'BUTTON' })
  assert.equal(p.calls.install, 0, 'Enter on a button presses that button, not Continue')
  key('Enter')
  assert.equal(p.calls.install, 1)
  assert.deepEqual(p.visible(), ['s-fr-project'])
  key('Escape')
  assert.ok(!p.calls.actions.includes('firstrun-skip'), 'the wait has nothing to skip')
  p.els['fr-back'].click()
  key('Escape')
  assert.ok(p.calls.actions.includes('firstrun-skip'))
  assert.equal(p.calls.install, 1)
  assert.deepEqual(p.visible(), ['s-installing'], 'after Skip setup the install shows as it is')
})

test('the strip says each part of the install in plain words, and the ways out of a wait', async () => {
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle', lines: [] } })
  await p.flush()
  p.els['do-install'].click()
  const cases = [
    [{ state: 'running', waiting: '', lines: ['[mindflock] platform: Darwin arm64'] }, 'starting'],
    [{ state: 'running', waiting: '', lines: ['[mindflock] installing uv 0.8.0 (…)'] }, 'getting the tools it runs on'],
    [{ state: 'running', waiting: '', lines: ['[mindflock] uv installed: uv 0.8.0', '[mindflock] installing MindFlock from MindFlock/MindFlock@v1.0.0 (commit abc)…'] }, 'downloading MindFlock'],
    [{ state: 'running', waiting: '', lines: ['[mindflock] installed: /Users/x/.local/bin/mindflock (mindflock 1.0.0)'] }, 'almost done'],
    [{ state: 'running', waiting: 'xcode', lines: [] }, 'waiting for Apple’s installer'],
    [{ state: 'running', waiting: 'homebrew-run', lines: [] }, 'Homebrew is installing in Terminal'],
  ]
  for (const [inst, words] of cases) {
    p.state.inst = inst
    await p.poll()
    assert.deepEqual(p.visible(), ['s-fr-project'], JSON.stringify(inst))
    assert.equal(p.els['strip-lead'].textContent, 'Getting MindFlock ready…')
    assert.equal(p.els['strip-detail'].textContent, words)
    assert.ok(!/engine|tmux/i.test(p.els['strip-detail'].textContent))
    assert.equal(p.els['strip-xcode'].hidden, inst.waiting !== 'xcode')
    assert.equal(p.els['strip-brew-skip'].hidden, inst.waiting !== 'homebrew-run')
  }
  // The agent picked, already on this computer, is named after the phase.
  assert.equal(p.els['strip-agent'].hidden, false)
  assert.equal(p.els['strip-agent-name'].textContent, 'Codex')
  assert.ok(html.includes('<span class="ok">✓</span> <span id="strip-agent-name"></span>, installed'))

  p.state.inst = { state: 'done', waiting: '', lines: [] }
  p.state.diag = Object.assign({}, NOT_INSTALLED, { state: 'starting', start: { view: 'starting' } })
  await p.poll()
  assert.deepEqual(p.visible(), ['s-fr-project'], 'the card stays until the app opens')
  assert.equal(p.els['strip-lead'].textContent, 'MindFlock is ready')
})

test('the Homebrew question leaves the step for its own screen', async () => {
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle', lines: [] } })
  await p.flush()
  p.els['do-install'].click()
  p.state.inst = { state: 'running', waiting: 'homebrew', lines: [] }
  await p.poll()
  assert.deepEqual(p.visible(), ['s-needs-homebrew'])
})

test('a failed install shows "The install didn’t finish" in the card, with Try again, diagnostics and the log tail', async () => {
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle', lines: [] } })
  await p.flush()
  p.els['do-install'].click()
  const lines = Array.from({ length: 30 }, (_, i) => 'line ' + i)
  p.state.inst = { state: 'failed', waiting: '', lines, command: 'curl -LsSf https://x/install.sh | sh' }
  await p.poll()
  assert.deepEqual(p.visible(), ['s-installing'])
  assert.equal(p.els['fr-strip'].hidden, true)
  assert.equal(p.els['inst-title'].textContent, 'The install didn’t finish')
  assert.equal(p.els['do-retry'].hidden, false)
  assert.equal(p.els['inst-copy-diag'].hidden, false)
  assert.equal(p.els['inst-log'].textContent, lines.slice(-15).join('\n'), 'the log’s tail')
  assert.ok(p.els['inst-manual'].textContent.includes('curl -LsSf'))

  // Try again: the install again, and straight back to the step.
  p.els['do-retry'].click()
  assert.equal(p.calls.install, 2)
  assert.deepEqual(p.visible(), ['s-fr-project'])
  assert.equal(p.els['fr-strip'].hidden, false)
})

test('a server that dies on boot after the install gets its own screen, not the step', async () => {
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle', lines: [] } })
  await p.flush()
  p.els['do-install'].click()
  p.state.inst = { state: 'done', waiting: '', lines: [] }
  p.state.diag = Object.assign({}, NOT_INSTALLED, {
    state: 'starting', start: { view: 'failed-to-start', tail: ['boom'], exited: { code: 1, at: 1 } },
  })
  await p.poll()
  assert.deepEqual(p.visible(), ['s-failed-to-start'])
})

test('a reloaded page opens where main kept the card', async () => {
  const card = { active: true, agent: 'claude', step: 2, skipped: false }
  const p = loadPage({ diag: NOT_INSTALLED, inst: { state: 'running', waiting: '', lines: [], card } })
  await p.flush()
  assert.deepEqual(p.visible(), ['s-fr-project'])
  assert.equal(p.calls.install, 0)
})

test('WSL: the step says where it installs; native Windows and macOS do not', async () => {
  const wsl = loadPage({ diag: Object.assign({}, NOT_INSTALLED, { platform: 'win32', engine: 'wsl', distro: 'Ubuntu' }), inst: { state: 'idle' } })
  await wsl.flush()
  assert.equal(wsl.els['ni-where'].hidden, false)
  const mac = loadPage({ diag: NOT_INSTALLED, inst: { state: 'idle' } })
  await mac.flush()
  assert.equal(mac.els['ni-where'].hidden, true)
})

// ---- main.js: the card's choices, the tiles and the hand-off ---------------

function mainCard () {
  const ctx = {
    firstRunCard: { active: false, agent: '', step: 1, skipped: false },
    path, require,
  }
  vm.createContext(ctx)
  // The real agent list, as a var so it lands on the context.
  vm.runInContext(/const CARD_AGENTS = \[[\s\S]*?\n\]/.exec(mainJs)[0].replace('const ', 'var '), ctx)
  vm.runInContext(['function cardAction', 'function cardQuery', 'function agentBinDirs', 'function listCardAgents']
    .map((n) => cut(mainJs, n)).join('\n'), ctx)
  return ctx
}

test('main takes the card’s choices by action name, and nothing else', () => {
  const m = mainCard()
  assert.equal(vm.runInContext("cardAction('copy-diagnostics')", m), null)
  assert.equal(vm.runInContext("cardAction('firstrun-agent:aider')", m).ok, false)
  assert.equal(vm.runInContext("cardAction('firstrun-step:3')", m).ok, false)
  assert.equal(vm.runInContext("cardAction('firstrun-agent:codex;rm')", m), null)
  assert.equal(m.firstRunCard.active, false)
  vm.runInContext("cardAction('firstrun-agent:codex'); cardAction('firstrun-step:2')", m)
  assert.deepEqual({ ...m.firstRunCard }, { active: true, agent: 'codex', step: 2, skipped: false })
  vm.runInContext("cardAction('firstrun-skip')", m)
  assert.equal(m.firstRunCard.skipped, true)
})

test('the hand-off: the step and agent ride with ?setup=1 only, step 2 only for an agent already here', () => {
  const m = mainCard()
  const q = (card, owed, agents) => JSON.parse(JSON.stringify(m.cardQuery(card, owed, agents)))
  const agents = [{ id: 'claude', found: false }, { id: 'codex', found: true }]
  const at2 = (agent) => ({ active: true, agent, step: 2, skipped: false })
  assert.deepEqual(q(at2('codex'), false, agents), {}, 'no hand-off owed: nothing')
  assert.deepEqual(q({ active: false, agent: '', step: 1, skipped: false }, true, agents), {})
  assert.deepEqual(q(at2('codex'), true, agents), { fr_step: '2', fr_agent: 'codex' })
  assert.deepEqual(q(at2('claude'), true, agents), { fr_step: '1', fr_agent: 'claude' },
    'an agent still to install opens on step 1, where the app installs it')
  assert.deepEqual(q({ active: true, agent: 'codex', step: 2, skipped: true }, true, agents), { fr_skip: '1' })
  // appUrl adds it after the setup query, gated on that query.
  const url = cut(mainJs, 'function appUrl')
  assert.ok(url.indexOf('fl.setupQuery(firstRunDeps, isFirstLaunchDone())') < url.indexOf('cardQuery(firstRunCard, !!q.setup, cardAgents())'))
})

test('the tiles: found from the folders agents install into, no command run; no state on Windows', () => {
  const m = mainCard()
  // Paths are joined the way the machine running the test joins them (the
  // code uses the host's path module), so this holds on a Windows runner too.
  const codexBin = path.join('/home/u', '.local/bin', 'codex')
  const claudeLogo = path.join('/logos', 'claude.svg')
  const present = new Set([codexBin, claudeLogo])
  const list = m.listCardAgents({
    platform: 'linux', env: { PATH: '/usr/bin' }, home: '/home/u',
    exists: (p) => present.has(p), logoDir: '/logos',
  })
  assert.deepEqual(JSON.parse(JSON.stringify(list.map((a) => [a.id, a.found]))), [['claude', false], ['codex', true], ['gemini', false], ['opencode', false]])
  assert.equal(list[0].logo, require('url').pathToFileURL(claudeLogo).href)
  assert.equal(list[1].logo, '', 'a logo file the build lacks: none')
  const win = m.listCardAgents({ platform: 'win32', env: {}, home: 'C:\\u', exists: () => true, logoDir: '' })
  assert.ok(win.every((a) => a.found === null))
  // No child process anywhere in the card's code.
  for (const n of ['function cardAction', 'function cardQuery', 'function agentBinDirs', 'function listCardAgents', 'function cardAgents']) {
    assert.ok(!/spawn|execSync|execFile|child_process/.test(cut(mainJs, n)), n)
  }
})

test('the logos ship with the app: the four tile logos, from the frontend’s real files', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'))
  const res = pkg.build.extraResources.find((r) => r.to === 'agents')
  assert.ok(res && res.from === '../frontend/public/agents')
  for (const f of res.filter) assert.ok(fs.existsSync(path.join(root, '..', 'frontend', 'public', 'agents', f)), f)
  assert.ok(mainJs.includes("path.join(process.resourcesPath, 'agents')"))
})
