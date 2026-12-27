'use strict'
// The desktop app's OS-level presence, as pure logic (no Electron), shared
// with electron/test/presence.test.js. tray.js does the Electron half.
//
//   * needsYouReason / summarize: what GET /api/instances says — how many
//     sessions on THIS machine have an agent turn running, and which sessions
//     need the person, worded as the web UI's bell words them
//     (frontend/src/lib/sessionState.ts deriveSessionState, the rows whose
//     `inBell` is true; components/sidebar/ordering.ts attentionItems).
//   * steady: a needs-you item shows once two polls in a row agree, so one
//     poll's flicker never blinks the dot; it goes the moment it is answered.
//   * awakeStep: keep the computer awake (powerSaveBlocker
//     'prevent-app-suspension') while something works, let go a short settle
//     time after the last working turn; the mode decides whether battery
//     power lets it hold at all.
//   * menuModel / tooltip / overlayName: what the tray, its menu and the
//     taskbar overlay say.

// --- Keep awake: the setting ---------------------------------------------------

// 'plugged' keep awake while agents work, only on AC power (the default where
//           the OS says which: macOS and Windows)
// 'always'  also on battery
// 'off'     never (the default on Linux, where Electron cannot tell AC from
//           battery: the owner often runs on battery, so no guessing)
const AWAKE_MODES = ['plugged', 'always', 'off']

function powerKnown (platform) {
  return platform === 'darwin' || platform === 'win32'
}

function defaultAwakeMode (platform) {
  return powerKnown(platform) ? 'plugged' : 'off'
}

// The mode stored in keep-awake.json, or the platform's default. 'plugged' on
// a platform that can't tell the power source reads as off.
function awakeMode (stored, platform) {
  const m = stored && typeof stored === 'object' ? stored.mode : stored
  if (!AWAKE_MODES.includes(m)) return defaultAwakeMode(platform)
  if (m === 'plugged' && !powerKnown(platform)) return 'off'
  return m
}

// keep-awake.json -> the stored object ({} when missing or unreadable).
function readAwakeFile (text) {
  try {
    const o = JSON.parse(String(text || ''))
    return o && typeof o === 'object' && !Array.isArray(o) ? o : {}
  } catch (e) { return {} }
}

// --- What the instances list says -------------------------------------------

// A remote device's or a peer link's session (`<device>::<title>`): it runs
// on another computer, so it never keeps this one awake.
function isRemote (row) {
  return String((row && row.title) || '').indexOf('::') !== -1
}

function verifyNeeds (v) {
  if (!v || typeof v !== 'object') return ''
  if (v.state === 'needs_you') return 'Confirm verified'
  if (v.state === 'failed') return 'Verify failed'
  if (v.state === 'blocked') return 'Verify blocked'
  return ''
}

// Why `row` needs the person, in the bell's words, or '' when it doesn't.
// Mirrors the order of deriveSessionState: the first rule that speaks wins.
// Left out on purpose: the "agent can't launch" states (they need GET
// /api/setup) and "pushed — ready for PR" (a ship-stage fact, not a request
// that should light a dot on the desktop).
function needsYouReason (row) {
  if (!row || typeof row !== 'object' || !row.title) return ''
  if (row.pending || row.workspace_missing || row.status === 'paused' || row.moving) return ''
  if (row.waiting_for_memory) return ''
  if (row.start_failed) return ''
  if (row.status === 'loading') return ''
  // Held offline after a crash: one rail notice, never the bell.
  if (row.held_offline && !row.device) return ''
  if (row.sleeping) return ''
  const setup = row.setup
  const setupHolds = setup && setup.hold !== false
  if (setup && setup.state === 'running' && setupHolds) return ''
  const verify = verifyNeeds(row.verify)
  // A verify checker (hidden off the rail): only its verify waits on you.
  if (row.hidden_by === 'verify') return verify
  if (setup && setup.state === 'failed' && setupHolds) return 'Setup failed'
  const act = String(row.activity || 'idle')
  if (act === 'clarify') return 'Question'
  const asked = !!(row.asking && typeof row.asking === 'object' && row.asking.kind === 'question')
  const fl = row.flight && typeof row.flight === 'object' ? row.flight : null
  if (fl && fl.state === 'waiting_you' && fl.step) {
    const stepTitle = String(fl.step.title || '').trim()
    // A verify stop whose verify already says it keeps the verify's words.
    if (!(fl.step.kind === 'verify' && verify && fl.step.actor !== 'you')) {
      return stepTitle ? 'Needs you: ' + stepTitle : 'Needs you'
    }
  }
  if (fl && fl.id && fl.state === 'halted' && !asked) return 'Halted'
  if (fl && fl.id && fl.state === 'paused' && fl.reason === 'halt point' && !asked) {
    const stepTitle = String((fl.step && fl.step.title) || '').trim()
    return stepTitle ? 'Paused before ' + stepTitle : 'Paused before its halt point'
  }
  if (row.verify && row.verify.state === 'verifying' && act !== 'limit' && act !== 'offline') return ''
  if (act === 'working' || act === 'limit') return ''
  if (act === 'offline') {
    if (row.order && row.order.state === 'held') return ''
    if (row.auto_revive && row.auto_revive.state === 'pending') return ''
    return 'Offline'
  }
  if (verify) return verify
  if (asked) return 'Question'
  if (row.stage === 'interrupt') {
    const step = String(row.failed_step || '').trim()
    return 'Pre-commit failed' + (step ? ' at ' + step : '')
  }
  if (row.check && row.check.state === 'failed' && !row.check.stale) return 'Checks failing'
  return ''
}

// The bell's order: a question first, then what is broken, then failing checks.
function reasonRank (reason) {
  if (reason === 'Question') return 0
  if (reason === 'Checks failing') return 2
  return 1
}

// GET /api/instances rows -> { ok, working, needs: [{ title, reason }] }.
// `rows` that are not a list (server down, a refused read) -> ok: false and
// nothing counted: the tray goes plain rather than guessing.
function summarize (rows) {
  if (!Array.isArray(rows)) return { ok: false, working: 0, needs: [] }
  let working = 0
  const needs = []
  for (const r of rows) {
    if (!r || typeof r !== 'object') continue
    if (r.activity === 'working' && !isRemote(r) && r.status !== 'paused') working++
    const reason = needsYouReason(r)
    if (reason) needs.push({ title: String(r.title), reason })
  }
  needs.sort((a, b) => reasonRank(a.reason) - reasonRank(b.reason) || a.title.localeCompare(b.title))
  return { ok: true, working, needs }
}

// The needs-you items to show: those this poll and the one before both saw
// (by title). `prev` null = no poll before (the first one after a start or an
// outage): nothing shows until a second poll agrees.
function steady (prev, cur) {
  if (!Array.isArray(prev)) return []
  const seen = new Set(prev.map((n) => n.title))
  return (cur || []).filter((n) => seen.has(n.title))
}

// --- Keep awake: the decision -------------------------------------------------

const AWAKE_SETTLE_MS = 45 * 1000

// One step of the keep-awake state machine. `st`: { holding, lastWorkAt }.
// `input`: { now, working (count), mode, onBattery, platform }. -> the next
// state plus `why`, one line for main.log and the tray menu.
//   - the mode and the power source say whether holding is allowed at all;
//   - allowed and something works: hold (and remember when);
//   - allowed, nothing works: keep holding until AWAKE_SETTLE_MS after the
//     last working turn (a turn boundary or one bad poll never lets go);
//   - not allowed: let go now.
function awakeStep (st, input) {
  const now = Number(input.now) || 0
  const prev = st || { holding: false, lastWorkAt: 0 }
  const working = Math.max(0, Number(input.working) || 0)
  const mode = awakeMode(input.mode, input.platform)
  const lastWorkAt = working > 0 ? now : (prev.lastWorkAt || 0)
  if (mode === 'off') return { holding: false, lastWorkAt, why: 'off' }
  if (mode === 'plugged' && input.onBattery) return { holding: false, lastWorkAt, why: 'on battery' }
  if (working > 0) return { holding: true, lastWorkAt, why: 'working' }
  if (prev.holding && lastWorkAt && now - lastWorkAt < AWAKE_SETTLE_MS) return { holding: true, lastWorkAt, why: 'settling' }
  return { holding: false, lastWorkAt, why: 'idle' }
}

// --- What the tray says --------------------------------------------------------

function plural (n, one, many) { return n + ' ' + (n === 1 ? one : many) }

// The tray tooltip. `name`: the product name ("MindFlock", "MindFlock (dev)").
function tooltip (sum, n, name) {
  const app = name || 'MindFlock'
  if (!sum || !sum.ok) return app + ' — can\'t reach its server'
  if (n > 0) return app + ' — ' + plural(n, 'session needs you', 'sessions need you')
  return app
}

// The keep-awake status line under the toggle.
function awakeLine (awake, mode, working) {
  if (mode === 'off') return ''
  if (awake && awake.holding) {
    return working > 0
      ? 'Keeping this computer awake — ' + plural(working, 'session', 'sessions') + ' working'
      : 'Keeping this computer awake a little longer'
  }
  if (awake && awake.why === 'on battery') return 'On battery — sleep is allowed'
  return 'Nothing working — sleep is allowed'
}

// The keep-awake switch's name: the same words as Settings › General
// (frontend KEEP_AWAKE_LABEL), checked by electron/test/presence.test.js.
const AWAKE_LABEL = 'Keep this computer awake'

// A menu label: Windows / Linux read '&' as a mnemonic marker, so it is
// doubled; one line, at most `max` characters.
function menuText (s, max) {
  let t = String(s == null ? '' : s).replace(/[\r\n\t]+/g, ' ').trim()
  const cap = max || 60
  if (t.length > cap) t = t.slice(0, cap - 1).trimEnd() + '…'
  return t.replace(/&/g, '&&')
}

const MENU_SESSIONS_MAX = 8

// The tray menu as plain data (tray.js turns it into an Electron Menu).
// `count`: THE Needs you count (GET /api/decisions), the badge's number;
// the sessions listed are the asks it can name, "and N more…" opens the rest.
//   { kind: 'label', label }                 a line that can't be clicked
//   { kind: 'session', label, title }        focus the window on that session
//   { kind: 'open', label }                  Open MindFlock
//   { kind: 'awake', label, choices: [{ mode, label, checked }] }
//   { kind: 'separator' } · { kind: 'quit', label }
function menuModel (o) {
  const sum = o.summary || { ok: false, working: 0, needs: [] }
  const needs = o.needs || []
  const total = typeof o.count === 'number' ? o.count : needs.length
  const items = []
  if (!sum.ok) {
    items.push({ kind: 'label', label: 'Can\'t reach MindFlock\'s server' })
  } else if (total > 0) {
    items.push({ kind: 'label', label: plural(total, 'session needs you', 'sessions need you') })
    const listed = needs.slice(0, Math.min(MENU_SESSIONS_MAX, total))
    for (const n of listed) {
      items.push({ kind: 'session', title: n.title, label: menuText(n.title, 40) + ' — ' + menuText(n.reason, 40) })
    }
    if (total > listed.length) {
      items.push({ kind: 'open', label: 'and ' + (total - listed.length) + ' more…' })
    }
  } else {
    items.push({ kind: 'label', label: 'Nothing needs you' })
  }
  items.push({ kind: 'separator' })
  const mode = awakeMode(o.mode, o.platform)
  const choices = []
  if (powerKnown(o.platform)) choices.push({ mode: 'plugged', label: 'While agents work, plugged in' })
  choices.push({ mode: 'always', label: powerKnown(o.platform) ? 'While agents work, on battery too' : 'While agents work' })
  choices.push({ mode: 'off', label: 'Off' })
  items.push({
    kind: 'awake',
    label: AWAKE_LABEL,
    choices: choices.map((c) => Object.assign(c, { checked: c.mode === mode })),
  })
  const line = sum.ok ? awakeLine(o.awake, mode, sum.working) : ''
  if (line) items.push({ kind: 'label', label: line })
  items.push({ kind: 'separator' })
  items.push({ kind: 'open', label: 'Open ' + (o.name || 'MindFlock') })
  items.push({ kind: 'quit', label: 'Quit ' + (o.name || 'MindFlock') })
  return items
}

// The file name (under electron/tray/) of the Windows taskbar overlay for `n`
// sessions needing you: overlay-1.png … overlay-9.png, overlay-9plus.png;
// null for none.
function overlayName (n) {
  const k = Math.floor(Number(n) || 0)
  if (k <= 0) return null
  return 'overlay-' + (k > 9 ? '9plus' : String(k)) + '.png'
}

// The tray icon's file name (under electron/tray/). macOS gets the template
// (monochrome, recoloured by the menu bar); the rest the app's own tile.
function trayIconName (platform, dot) {
  if (platform === 'darwin') return dot ? 'trayDotTemplate.png' : 'trayTemplate.png'
  return dot ? 'tray-dot.png' : 'tray.png'
}

// --- Polling -----------------------------------------------------------------

const POLL_MS = 5000          // the web UI polls the same list every ~4 s
const POLL_DOWN_MS = 15000    // the server is down or refusing: look less often

function pollDelay (ok) { return ok ? POLL_MS : POLL_DOWN_MS }

module.exports = {
  AWAKE_MODES, AWAKE_SETTLE_MS, MENU_SESSIONS_MAX, POLL_MS, POLL_DOWN_MS,
  powerKnown, defaultAwakeMode, awakeMode, readAwakeFile,
  isRemote, needsYouReason, summarize, steady,
  AWAKE_LABEL, awakeStep, tooltip, awakeLine, menuText, menuModel, overlayName, trayIconName, pollDelay,
}
