'use strict'
// `node --test electron/test` — the desktop app's OS-level presence: what the
// instances list says (presence.js), the keep-awake decision, the tray's
// words and menu, the committed icons (tray/make-icons.js), and tray.js
// driven with fake Electron objects and a fake clock. Then the main.js /
// preload.js wiring, pinned by shape (main.js is not requirable: electron).
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { EventEmitter } = require('node:events')
const pr = require('../presence')
const { createPresence, FIRST_LOOK_MS, TOKEN_RETRY_MS } = require('../tray')
const icons = require('../tray/make-icons')

const root = path.join(__dirname, '..')
const mainJs = fs.readFileSync(path.join(root, 'main.js'), 'utf8')
const preloadJs = fs.readFileSync(path.join(root, 'preload.js'), 'utf8')
const pkg = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'))

const row = (o) => Object.assign({ title: 't', status: 'running', activity: 'idle' }, o)

// --- needs you ---------------------------------------------------------------

test('a session needs you for what the bell lists, in its words', () => {
  assert.equal(pr.needsYouReason(row({ activity: 'clarify' })), 'Question')
  assert.equal(pr.needsYouReason(row({ asking: { kind: 'question', text: 'which?' } })), 'Question')
  assert.equal(pr.needsYouReason(row({ activity: 'offline' })), 'Offline')
  assert.equal(pr.needsYouReason(row({ stage: 'interrupt', failed_step: 'ruff' })), 'Pre-commit failed at ruff')
  assert.equal(pr.needsYouReason(row({ check: { state: 'failed' } })), 'Checks failing')
  assert.equal(pr.needsYouReason(row({ setup: { state: 'failed' } })), 'Setup failed')
  assert.equal(pr.needsYouReason(row({ verify: { state: 'needs_you' } })), 'Confirm verified')
  assert.equal(pr.needsYouReason(row({ verify: { state: 'failed' } })), 'Verify failed')
  assert.equal(pr.needsYouReason(row({ verify: { state: 'blocked' } })), 'Verify blocked')
  assert.equal(pr.needsYouReason(row({ flight: { id: 'f', state: 'waiting_you', step: { title: 'Review', actor: 'you' } } })), 'Needs you: Review')
  assert.equal(pr.needsYouReason(row({ flight: { id: 'f', state: 'halted', step: {} } })), 'Halted')
  assert.equal(pr.needsYouReason(row({ flight: { id: 'f', state: 'paused', reason: 'halt point', step: { title: 'Ship' } } })), 'Paused before Ship')
})

test('nothing calm, working or out of the bell lights the dot', () => {
  for (const r of [
    row({}), row({ activity: 'working' }), row({ activity: 'limit' }),
    row({ activity: 'clarify', status: 'paused' }), row({ activity: 'clarify', workspace_missing: true }),
    row({ activity: 'offline', held_offline: true }), row({ activity: 'offline', sleeping: { reason: 'idle' } }),
    row({ activity: 'offline', order: { state: 'held' } }), row({ activity: 'offline', auto_revive: { state: 'pending' } }),
    row({ check: { state: 'failed', stale: true } }), row({ status: 'loading', activity: 'clarify' }),
    row({ pending: true, activity: 'clarify' }), row({ stage: 'pushed' }), row({ verify: { state: 'passed' } }),
    row({ verify: { state: 'verifying' }, activity: 'idle' }), row({ flight: { id: 'f', state: 'paused' } }),
    row({ setup: { state: 'running' }, activity: 'clarify' }), { activity: 'clarify' }, null,
  ]) assert.equal(pr.needsYouReason(r), '', JSON.stringify(r))
})

test('the rules keep deriveSessionState\'s order', () => {
  // A dialog beats a working reading is impossible (one activity), but it beats a verify.
  assert.equal(pr.needsYouReason(row({ activity: 'clarify', verify: { state: 'failed' } })), 'Question')
  // Working hides a stale check failure (the agent is on it).
  assert.equal(pr.needsYouReason(row({ activity: 'working', check: { state: 'failed' } })), '')
  // A verify waiting on you outranks a question in its reply.
  assert.equal(pr.needsYouReason(row({ verify: { state: 'needs_you' }, asking: { kind: 'question' } })), 'Confirm verified')
  // A verify checker only speaks for its verify.
  assert.equal(pr.needsYouReason(row({ hidden_by: 'verify', activity: 'offline' })), '')
  assert.equal(pr.needsYouReason(row({ hidden_by: 'verify', verify: { state: 'failed' } })), 'Verify failed')
  // A flight parked on a verify stop whose verify speaks keeps the verify's words.
  assert.equal(pr.needsYouReason(row({
    verify: { state: 'needs_you' },
    flight: { id: 'f', state: 'waiting_you', step: { kind: 'verify', actor: 'agent', title: 'Verify' } },
  })), 'Confirm verified')
})

test('summarize counts this machine\'s working turns and sorts the needs like the bell', () => {
  const s = pr.summarize([
    row({ title: 'b', activity: 'working' }),
    row({ title: 'mac::c', activity: 'working' }),           // another device: not ours to keep awake
    row({ title: 'z', check: { state: 'failed' } }),
    row({ title: 'y', activity: 'offline' }),
    row({ title: 'mac::x', activity: 'clarify' }),           // but it does need you
    row({ title: 'a', activity: 'clarify' }),
  ])
  assert.equal(s.ok, true)
  assert.equal(s.working, 1)
  assert.deepEqual(s.needs.map((n) => n.title), ['a', 'mac::x', 'y', 'z'])
  assert.deepEqual(pr.summarize(null), { ok: false, working: 0, needs: [] })
  assert.deepEqual(pr.summarize({ error: 'x' }), { ok: false, working: 0, needs: [] })
})

test('steady shows an item only once two polls agree, and drops it at once', () => {
  const a = [{ title: 'a', reason: 'Question' }]
  assert.deepEqual(pr.steady(null, a), [])
  assert.deepEqual(pr.steady(a, a), a)
  assert.deepEqual(pr.steady(a, []), [])
  assert.deepEqual(pr.steady([], a), [])
})

// --- keep awake ----------------------------------------------------------------

test('the default is "while plugged in" where the OS tells, off elsewhere', () => {
  assert.equal(pr.awakeMode(undefined, 'win32'), 'plugged')
  assert.equal(pr.awakeMode({}, 'darwin'), 'plugged')
  assert.equal(pr.awakeMode({}, 'linux'), 'off')
  assert.equal(pr.awakeMode({ mode: 'plugged' }, 'linux'), 'off')
  assert.equal(pr.awakeMode({ mode: 'always' }, 'linux'), 'always')
  assert.equal(pr.awakeMode({ mode: 'off' }, 'win32'), 'off')
  assert.equal(pr.awakeMode({ mode: 'nonsense' }, 'win32'), 'plugged')
  assert.deepEqual(pr.readAwakeFile('{"mode":"always"}'), { mode: 'always' })
  assert.deepEqual(pr.readAwakeFile('not json'), {})
  assert.deepEqual(pr.readAwakeFile('[1]'), {})
})

test('awakeStep holds while working and lets go a settle time after', () => {
  const base = { mode: 'always', onBattery: false, platform: 'win32' }
  let st = pr.awakeStep(null, Object.assign({ now: 1000, working: 2 }, base))
  assert.equal(st.holding, true)
  st = pr.awakeStep(st, Object.assign({ now: 1000 + 10000, working: 0 }, base))
  assert.deepEqual([st.holding, st.why], [true, 'settling'])
  st = pr.awakeStep(st, Object.assign({ now: 1000 + pr.AWAKE_SETTLE_MS, working: 0 }, base))
  assert.deepEqual([st.holding, st.why], [false, 'idle'])
  // Idle and never held: nothing to settle.
  assert.equal(pr.awakeStep(null, Object.assign({ now: 5, working: 0 }, base)).holding, false)
})

test('awakeStep: plugged-in mode lets go on battery at once; off never holds', () => {
  let st = pr.awakeStep(null, { now: 0, working: 1, mode: 'plugged', onBattery: false, platform: 'darwin' })
  assert.equal(st.holding, true)
  st = pr.awakeStep(st, { now: 1, working: 1, mode: 'plugged', onBattery: true, platform: 'darwin' })
  assert.deepEqual([st.holding, st.why], [false, 'on battery'])
  assert.equal(pr.awakeStep(null, { now: 0, working: 3, mode: 'always', onBattery: true, platform: 'darwin' }).holding, true)
  assert.equal(pr.awakeStep(null, { now: 0, working: 3, mode: 'off', onBattery: false, platform: 'darwin' }).holding, false)
  // Linux can't tell the power source: plugged reads as off.
  assert.equal(pr.awakeStep(null, { now: 0, working: 3, mode: 'plugged', onBattery: false, platform: 'linux' }).holding, false)
})

// --- what the tray says ------------------------------------------------------------

test('tooltip, overlay and icon names', () => {
  const ok = { ok: true, working: 0, needs: [] }
  assert.equal(pr.tooltip(ok, 0, 'MindFlock'), 'MindFlock')
  assert.equal(pr.tooltip(ok, 1, 'MindFlock'), 'MindFlock — 1 session needs you')
  assert.equal(pr.tooltip(ok, 3, 'MindFlock (dev)'), 'MindFlock (dev) — 3 sessions need you')
  assert.equal(pr.tooltip({ ok: false }, 0, 'MindFlock'), 'MindFlock — can\'t reach its server')
  assert.equal(pr.overlayName(0), null)
  assert.equal(pr.overlayName(4), 'overlay-4.png')
  assert.equal(pr.overlayName(12), 'overlay-9plus.png')
  assert.equal(pr.trayIconName('win32', false), 'tray.png')
  assert.equal(pr.trayIconName('linux', true), 'tray-dot.png')
  assert.equal(pr.trayIconName('darwin', false), 'trayTemplate.png')
  assert.equal(pr.trayIconName('darwin', true), 'trayDotTemplate.png')
  assert.equal(pr.menuText('a & b\nc'), 'a && b c')
  assert.equal(pr.menuText('x'.repeat(70), 10), 'x'.repeat(9) + '…')
})

test('the menu lists who needs you, the keep-awake choice, Open and Quit', () => {
  const needs = Array.from({ length: 10 }, (_, i) => ({ title: 's' + i, reason: 'Question' }))
  const m = pr.menuModel({
    summary: { ok: true, working: 2, needs }, needs, mode: 'plugged', platform: 'win32',
    awake: { holding: true, why: 'working' }, name: 'MindFlock',
  })
  assert.deepEqual(m[0], { kind: 'label', label: '10 sessions need you' })
  const sessions = m.filter((i) => i.kind === 'session')
  assert.equal(sessions.length, pr.MENU_SESSIONS_MAX)
  assert.deepEqual(sessions[0], { kind: 'session', title: 's0', label: 's0 — Question' })
  assert.ok(m.some((i) => i.kind === 'open' && i.label === 'and 2 more…'))
  const awake = m.find((i) => i.kind === 'awake')
  assert.deepEqual(awake.choices.map((c) => [c.mode, c.checked]), [['plugged', true], ['always', false], ['off', false]])
  assert.ok(m.some((i) => i.label === 'Keeping this computer awake — 2 sessions working'))
  assert.deepEqual(m.slice(-2).map((i) => [i.kind, i.label]), [['open', 'Open MindFlock'], ['quit', 'Quit MindFlock']])

  const linux = pr.menuModel({ summary: { ok: true, working: 0, needs: [] }, needs: [], mode: undefined, platform: 'linux' })
  assert.deepEqual(linux[0], { kind: 'label', label: 'Nothing needs you' })
  assert.deepEqual(linux.find((i) => i.kind === 'awake').choices.map((c) => [c.mode, c.checked]), [['always', false], ['off', true]])
  assert.ok(!linux.some((i) => /awake|sleep/i.test(i.label || '') && i.kind === 'label'), 'off: no status line')

  const down = pr.menuModel({ summary: { ok: false }, needs: [], mode: 'always', platform: 'darwin' })
  assert.deepEqual(down[0], { kind: 'label', label: 'Can\'t reach MindFlock\'s server' })
  const battery = pr.menuModel({ summary: { ok: true, working: 1, needs: [] }, needs: [], mode: 'plugged', platform: 'darwin', awake: { holding: false, why: 'on battery' } })
  assert.ok(battery.some((i) => i.label === 'On battery — sleep is allowed'))
})

// --- the icons ------------------------------------------------------------------

test('the committed tray icons are what make-icons.js draws from the logo now', () => {
  const want = icons.renderFromSource()
  const dir = path.join(root, 'tray')
  const pngs = fs.readdirSync(dir).filter((f) => f.endsWith('.png')).sort()
  assert.deepEqual(pngs, Object.keys(want).sort(), 'run: node electron/tray/make-icons.js')
  for (const f of pngs) {
    const got = icons.decodePng(fs.readFileSync(path.join(dir, f)))
    assert.equal(got.width, want[f].width, f)
    assert.deepEqual(Buffer.from(got.data), Buffer.from(want[f].data), f + ' is stale: run node electron/tray/make-icons.js')
  }
  for (const n of [0, 1, 5, 9, 10]) {
    const f = pr.overlayName(n)
    if (f) assert.ok(pngs.includes(f) && pngs.includes(f.replace('.png', '@2x.png')), f)
  }
  for (const p of ['win32', 'darwin', 'linux']) {
    for (const dot of [false, true]) assert.ok(pngs.includes(pr.trayIconName(p, dot)))
  }
})

test('the dot variants differ from the plain ones only near the top-right corner', () => {
  const r = icons.renderFromSource()
  for (const [plain, dot] of [['tray.png', 'tray-dot.png'], ['trayTemplate@2x.png', 'trayDotTemplate@2x.png']]) {
    const a = r[plain]; const b = r[dot]
    let changed = 0
    for (let y = 0; y < a.height; y++) {
      for (let x = 0; x < a.width; x++) {
        const i = (y * a.width + x) * 4
        if (a.data[i + 3] !== b.data[i + 3] || a.data[i] !== b.data[i]) {
          changed++
          assert.ok(x >= a.width / 2 - 1 && y <= a.height / 2, dot + ' changed (' + x + ',' + y + ')')
        }
      }
    }
    assert.ok(changed > 0, dot)
  }
  // The template is black + alpha only (macOS recolours it).
  const t = r['trayTemplate.png']
  for (let i = 0; i < t.width * t.height; i++) assert.deepEqual([t.data[i * 4], t.data[i * 4 + 1], t.data[i * 4 + 2]], [0, 0, 0])
})

test('the PNG codec round-trips', () => {
  const img = { width: 3, height: 2, data: new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24]) }
  const back = icons.decodePng(icons.encodePng(img))
  assert.deepEqual([back.width, back.height, Array.from(back.data)], [3, 2, Array.from(img.data)])
})

// --- tray.js with fakes --------------------------------------------------------------

// The tests' own folders: they go when the test process exits.
const ownTmps = []
process.once('exit', () => { for (const d of ownTmps) fs.rmSync(d, { recursive: true, force: true }) })

function harness (opts) {
  const o = opts || {}
  let clock = 1_000_000
  const timers = []
  const log = []
  const blocker = { next: 1, live: new Set(), starts: [] }
  const trays = []
  class FakeTray extends EventEmitter {
    constructor (img) {
      super()
      if (o.noTray) throw new Error('no status area')
      this.img = img; this.tip = ''; this.menu = null; this.destroyed = false
      trays.push(this)
    }
    setImage (img) { this.img = img }
    setToolTip (t) { this.tip = t }
    setContextMenu (m) { this.menu = m }
    destroy () { this.destroyed = true }
  }
  const power = new EventEmitter()
  power.battery = !!o.battery
  power.isOnBatteryPower = () => power.battery
  const badges = []
  const overlays = []
  const win = { isDestroyed: () => false, setOverlayIcon: (img, desc) => overlays.push([img && img.file, desc]) }
  let rows = o.rows || []
  let status = 200
  const fetches = []
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'mf-presence-'))
  ownTmps.push(tmp)
  const focused = []
  const p = createPresence({
    electron: {
      Tray: FakeTray,
      Menu: { buildFromTemplate: (t) => ({ items: t }) },
      nativeImage: { createFromPath: (f) => ({ file: path.basename(f), isEmpty: () => false, setTemplateImage () {} }) },
      powerSaveBlocker: {
        start: (type) => { const id = blocker.next++; blocker.live.add(id); blocker.starts.push(type); return id },
        stop: (id) => blocker.live.delete(id),
        isStarted: (id) => blocker.live.has(id),
      },
      powerMonitor: power,
      app: { setBadgeCount: (n) => badges.push(n) },
    },
    platform: o.platform || 'win32',
    name: 'MindFlock',
    iconDir: '/icons',
    settingsFile: path.join(tmp, 'keep-awake.json'),
    fetchInstances: async (token) => { fetches.push(token); return { status: o.authToken && token !== o.authToken ? 401 : status, rows } },
    fetchCount: o.count === undefined ? undefined : async () => o.count,
    readToken: async () => o.authToken || '',
    mainWindow: () => win,
    focusSession: (t) => focused.push(t),
    openApp: () => focused.push('(open)'),
    quit: () => focused.push('(quit)'),
    timers: {
      setTimeout: (fn, ms) => { const t = { fn, at: clock + ms }; timers.push(t); return t },
      clearTimeout: (t) => { const i = timers.indexOf(t); if (i >= 0) timers.splice(i, 1) },
    },
    now: () => clock,
    log: (...a) => log.push(a.join(' ')),
  })
  // Run every timer due within `ms`, in order, letting each async tick finish.
  async function advance (ms) {
    const until = clock + ms
    for (;;) {
      timers.sort((a, b) => a.at - b.at)
      const t = timers[0]
      if (!t || t.at > until) break
      timers.shift()
      clock = t.at
      await t.fn()
    }
    clock = until
  }
  return {
    p, advance, blocker, trays, badges, overlays, power, log, fetches, focused, tmp,
    setRows: (r) => { rows = r }, setStatus: (s) => { status = s },
    tray: () => trays[0],
  }
}

const working = (title) => row({ title, activity: 'working' })
const asking = (title) => row({ title, activity: 'clarify' })

test('tray: plain at start, the dot after two polls agree, cleared at once', async () => {
  const h = harness({ rows: [asking('a')] })
  h.p.start()
  assert.equal(h.tray().img.file, 'tray.png')
  await h.advance(FIRST_LOOK_MS)
  assert.equal(h.tray().img.file, 'tray.png', 'one poll is not enough')
  await h.advance(pr.POLL_MS)
  assert.equal(h.tray().img.file, 'tray-dot.png')
  assert.equal(h.tray().tip, 'MindFlock — 1 session needs you')
  assert.deepEqual(h.overlays.at(-1), ['overlay-1.png', '1 session needs you'])
  const item = h.tray().menu.items.find((i) => i.label === 'a — Question')
  item.click()
  assert.deepEqual(h.focused, ['a'])
  h.setRows([row({ title: 'a' })])
  await h.advance(pr.POLL_MS)
  assert.equal(h.tray().img.file, 'tray.png')
  assert.deepEqual(h.overlays.at(-1), [null, ''])
  h.p.stop()
})

test('badge: the dock prints the server\'s one Needs you count (T-173)', async () => {
  // 5 cards wait (3 asks, 2 stopped or failing) though one session asks.
  const h = harness({ rows: [asking('a')], platform: 'darwin', count: 5 })
  h.p.start()
  await h.advance(FIRST_LOOK_MS + pr.POLL_MS)
  assert.equal(h.badges.at(-1), 5)
  h.p.stop()
  // A server without the count: the sessions shown, as before.
  const old = harness({ rows: [asking('a')], platform: 'darwin', count: null })
  old.p.start()
  await old.advance(FIRST_LOOK_MS + pr.POLL_MS)
  assert.equal(old.badges.at(-1), 1)
  old.p.stop()
})

test('the tray and the badge say the same number: the server\'s one Needs you count', async () => {
  // 5 cards wait (3 asks, 2 stopped or failing) though one session asks.
  const h = harness({ rows: [asking('a')], platform: 'darwin', count: 5 })
  h.p.start()
  await h.advance(FIRST_LOOK_MS + pr.POLL_MS)
  assert.equal(h.badges.at(-1), 5)
  assert.equal(h.tray().tip, 'MindFlock — 5 sessions need you')
  const items = h.tray().menu.items
  assert.equal(items[0].label, '5 sessions need you')
  assert.equal(items[1].label, 'a — Question')
  // The ones it can't list open the app (its Needs you).
  assert.ok(items.some((i) => i.label === 'and 4 more…'))
  h.p.stop()
  // Nothing waits: no dot, no badge, though a stale ask is in the rows.
  const none = harness({ rows: [asking('a')], platform: 'darwin', count: 0 })
  none.p.start()
  await none.advance(FIRST_LOOK_MS + pr.POLL_MS)
  assert.equal(none.badges.at(-1), 0)
  assert.equal(none.tray().img.file, 'trayTemplate.png')
  assert.equal(none.tray().menu.items[0].label, 'Nothing needs you')
  none.p.stop()
})

test('keep awake has one wording: the tray\'s is Settings\' (Keep this computer awake, Off)', () => {
  const general = fs.readFileSync(path.join(root, '..', 'frontend', 'src', 'components', 'settings', 'screens', 'General.tsx'), 'utf8')
  const label = /export const KEEP_AWAKE_LABEL = "([^"]+)";/.exec(general)[1]
  const m = pr.menuModel({ summary: { ok: true, working: 1, needs: [] }, needs: [], mode: 'off', platform: 'darwin' })
  const awake = m.find((i) => i.kind === 'awake')
  assert.equal(awake.label, label)
  assert.deepEqual(awake.choices.map((c) => c.label), ['While agents work, plugged in', 'While agents work, on battery too', 'Off'])
  assert.ok(general.includes('{ value: "", label: "Off" }'))
  assert.ok(general.includes('{ value: "auto", label: "While agents work" }'))
  // The status lines say it the same way.
  assert.ok(general.includes('return "Keeping this computer awake now.";'))
  assert.ok(general.includes('return "Nothing working — sleep is allowed.";'))
})

test('tray: keep awake holds while working and lets go after the settle time', async () => {
  const h = harness({ rows: [working('a')] })
  h.p.start()
  await h.advance(FIRST_LOOK_MS)
  assert.equal(h.blocker.live.size, 1)
  assert.deepEqual(h.blocker.starts, ['prevent-app-suspension'])
  h.setRows([row({ title: 'a' })])
  await h.advance(pr.AWAKE_SETTLE_MS - pr.POLL_MS)
  assert.equal(h.blocker.live.size, 1, 'still settling')
  await h.advance(2 * pr.POLL_MS)
  assert.equal(h.blocker.live.size, 0, 'let go')
  assert.equal(h.blocker.starts.length, 1, 'held once, not per poll')
  h.p.stop()
})

test('tray: on battery the default lets go at once; "always" holds; "off" never', async () => {
  const h = harness({ rows: [working('a')], battery: true })
  h.p.start()
  await h.advance(FIRST_LOOK_MS)
  assert.equal(h.blocker.live.size, 0)
  assert.equal(h.p.state().why, 'on battery')
  h.p.setMode('always')
  assert.equal(h.blocker.live.size, 1)
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(h.tmp, 'keep-awake.json'), 'utf8')), { mode: 'always' })
  h.p.setMode('off')
  assert.equal(h.blocker.live.size, 0)
  // The choice is in the menu as radio items.
  const awake = h.tray().menu.items.find((i) => i.label === 'Keep this computer awake')
  assert.deepEqual(awake.submenu.map((c) => [c.label, c.checked]),
    [['While agents work, plugged in', false], ['While agents work, on battery too', false], ['Off', true]])
  awake.submenu[0].click()
  assert.equal(h.p.getMode(), 'plugged')
  // Plugging in: the power event looks again within a second.
  h.power.battery = false
  h.power.emit('on-ac')
  await h.advance(1000)
  assert.equal(h.blocker.live.size, 1)
  h.p.stop()
  assert.equal(h.blocker.live.size, 0, 'stop lets go')
  assert.equal(h.tray().destroyed, true)
})

test('tray: a server that is down makes the icon plain and looks less often', async () => {
  const h = harness({ rows: [asking('a'), working('b')] })
  h.p.start()
  await h.advance(FIRST_LOOK_MS + pr.POLL_MS)
  assert.equal(h.tray().img.file, 'tray-dot.png')
  h.setStatus(0)
  const before = h.fetches.length
  await h.advance(pr.POLL_MS)
  assert.equal(h.tray().img.file, 'tray.png')
  assert.equal(h.tray().tip, 'MindFlock — can\'t reach its server')
  await h.advance(pr.POLL_DOWN_MS - 1)
  assert.equal(h.fetches.length, before + 1, 'no look before POLL_DOWN_MS')
  // It comes back: the dot returns after two good polls.
  h.setStatus(200)
  await h.advance(1 + pr.POLL_MS)
  assert.equal(h.tray().img.file, 'tray-dot.png')
  h.p.stop()
})

test('tray: a refused read fetches the token once and keeps it', async () => {
  const h = harness({ rows: [asking('a')], authToken: 'tok' })
  h.p.start()
  await h.advance(FIRST_LOOK_MS)
  assert.deepEqual(h.fetches, ['', 'tok'])
  await h.advance(pr.POLL_MS)
  assert.deepEqual(h.fetches, ['', 'tok', 'tok'])
  assert.equal(h.tray().img.file, 'tray-dot.png')
  h.p.stop()
})

test('tray: an unreadable token is not re-read every poll', async () => {
  const h = harness({ rows: [], authToken: '' })
  // authToken '' never matches: every read is refused.
  h.setStatus(401)
  h.p.start()
  await h.advance(FIRST_LOOK_MS + 5 * pr.POLL_DOWN_MS)
  // One look per poll; the token read happened once (it gave nothing, so no retry fetch).
  assert.equal(h.fetches.length, 6)
  assert.ok(5 * pr.POLL_DOWN_MS < TOKEN_RETRY_MS)
  h.p.stop()
})

test('tray: macOS and Linux badge the dock / launcher instead of an overlay', async () => {
  const h = harness({ rows: [asking('a'), asking('b')], platform: 'darwin' })
  h.p.start()
  await h.advance(FIRST_LOOK_MS + pr.POLL_MS)
  assert.equal(h.tray().img.file, 'trayDotTemplate.png')
  assert.equal(h.badges.at(-1), 2)
  assert.equal(h.overlays.length, 0)
  h.p.stop()
})

test('tray: no status area (some Linux desktops) still keeps awake and badges', async () => {
  const h = harness({ rows: [working('a'), asking('b')], platform: 'linux', noTray: true })
  h.p.setMode('always')
  h.p.start()
  await h.advance(FIRST_LOOK_MS + pr.POLL_MS)
  assert.equal(h.trays.length, 0)
  assert.equal(h.blocker.live.size, 1)
  assert.equal(h.badges.at(-1), 1)
  assert.ok(h.log.some((l) => /tray: not available/.test(l)))
  h.p.stop()
})

// --- wiring -----------------------------------------------------------------------

test('main.js starts presence after the first window and stops it on quit', () => {
  assert.match(mainJs, /createWindow\(\)\n {2}startUpdateChecks\(\)\n {2}startPresence\(\)/)
  assert.match(mainJs, /app\.on\('will-quit', \(\) => \{[\s\S]{0,200}presence\.stop\(\)/)
  assert.match(mainJs, /fetchInstances: async \(token\) => \{\s*const r = await fetchLocalJSON\('\/api\/instances', 8000, token, \{ status: true, maxBytes: 16_000_000 \}\)/)
  assert.match(mainJs, /readToken: \(\) => \{ tokenCache = \{ value: '', at: 0 \}; return engineToken\(\) \}/)
  // A session notification makes the dot follow within a second.
  assert.match(mainJs, /drawAttention\(\); if \(presence\) presence\.refreshSoon\(\)/)
  // A tray pick opens the session the way a notification click does.
  assert.match(mainJs, /win\.webContents\.send\('notify:click', 'session:' \+ title\)/)
  assert.match(mainJs, /ipcMain\.handle\('awake:get'/)
  assert.match(mainJs, /ipcMain\.handle\('awake:set'/)
  assert.match(preloadJs, /exposeInMainWorld\('mfawake'/)
})

test('the packaged app carries the presence modules and icons', () => {
  for (const f of ['presence.js', 'tray.js', 'tray/*.png']) assert.ok(pkg.build.files.includes(f), f)
  assert.ok(!pkg.build.files.includes('tray/make-icons.js'))
})
