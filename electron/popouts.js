'use strict'
// Pop-out windows: a session — or a whole view, the Sky or To-do — in an OS
// window of its own, torn off the main window (frontend/src/lib/popout.ts is
// the page's half, preload.js `mfwin` the bridge). Pure helpers (no
// Electron; windows, timers and the disk are injected), shared with
// electron/test:
//
//   - keys: a session's is its title; a view's is VIEW_PREFIX + its name
//     ("\u0001view:sky"), the same key the page uses (popout.ts viewKey);
//   - placement: where a new pop-out goes (clamped onto a display's work
//     area) and where a saved one comes back (its own place while that is
//     still on a connected display; else onto the display it was on, when
//     that is still connected but moved; else the PRIMARY display);
//   - the saved list, `popouts: [{title, bounds, maximized, displayId}]` in
//     userData/window-state.json beside the main window's own entry;
//   - the registry: which title is in which window, kept in step with the
//     saved list, and told of every change.
//
// A pop-out the person closes (its ✕, the OS close, or the page's "Back")
// leaves the saved list; pop-outs that close because the main window closed
// or the app quit stay in it and reopen at the next launch.

// A pop-out's size when the page gives none, and the smallest it may be.
const DEFAULT_SIZE = { width: 900, height: 640 }
const MIN_SIZE = { width: 420, height: 300 }
// The page's query parameters (popout.ts POPOUT_PARAM, VIEW_PARAM).
const POPOUT_PARAM = 'popout'
const VIEW_PARAM = 'popview'
// A whole view in a window: its key (popout.ts VIEW_KEY_PREFIX + name). U+0001
// starts no session title anyone types; the names are the page's own views.
const VIEW_PREFIX = '\u0001view:'
const VIEWS = { sky: 'Sky', todo: 'To-do' }
// More than anyone tears off; a cap so a corrupt file can't open hundreds.
const MAX_SAVED = 24
// Moves and resizes arrive continuously while dragging: one write per burst.
const SAVE_DEBOUNCE_MS = 400

const finite = (n) => typeof n === 'number' && Number.isFinite(n)
const clamp = (n, lo, hi) => Math.min(Math.max(n, lo), hi)

// A session title as the page names one: non-empty, one line, bounded (the
// same rule as main.js's `session:<title>` notify target).
function isTitle (t) {
  return typeof t === 'string' && t.trim() !== '' && t.length <= 512 && !/[\n\r\0]/.test(t)
}

// The view a key names ("sky", "todo"), or null for a session's title.
function viewOf (key) {
  if (typeof key !== 'string' || !key.startsWith(VIEW_PREFIX)) return null
  const v = key.slice(VIEW_PREFIX.length)
  return Object.prototype.hasOwnProperty.call(VIEWS, v) ? v : null
}

// What a person reads for a key: the session's title, or the view's name.
function displayName (key) {
  const v = viewOf(key)
  return v ? VIEWS[v] : String(key)
}

// The page a pop-out of `title` loads: the app itself with ?popout=<title>
// (popout.ts popoutUrl), or ?popview=<view> for a view's key. `extra` adds
// query parameters (a sign-in token).
function popoutUrl (origin, title, extra) {
  const v = viewOf(title)
  let u = String(origin || '').replace(/\/+$/, '') + '/?' +
    (v ? VIEW_PARAM + '=' + v : POPOUT_PARAM + '=' + encodeURIComponent(title))
  for (const k of Object.keys(extra || {})) u += '&' + encodeURIComponent(k) + '=' + encodeURIComponent(extra[k])
  return u
}

// The OS window title (taskbar, alt-tab, macOS Window menu).
function windowTitle (title, dev) {
  return displayName(title) + ' — MindFlock' + (dev ? ' (dev)' : '')
}

const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])

// The page a pop-out shows while the server doesn't answer (main.js loads it
// as a data: URL and retries the real one with backoff). The main window has
// the diagnostics (offline.html); this one only says it is waiting, and is
// draggable by its top strip — the shell's – □ ✕ are injected over it.
function offlinePage (title) {
  const t = escapeHtml(displayName(title))
  return '<!doctype html><html><head><meta charset="utf-8"><title>' + t + ' — MindFlock</title>' +
    '<style>html,body{margin:0;height:100%;background:#0f1117;color:#d7dae3;' +
    'font:14px system-ui,"Segoe UI",sans-serif}' +
    '#bar{height:40px;-webkit-app-region:drag;display:flex;align-items:center;padding:0 14px;color:#8a90a2}' +
    '#msg{display:flex;flex-direction:column;align-items:center;justify-content:center;height:calc(100% - 80px);gap:6px}' +
    '#msg small{color:#8a90a2}</style></head><body><div id="bar">' + t + '</div>' +
    '<div id="msg"><div>Waiting for MindFlock…</div><small>This window reconnects by itself.</small></div>' +
    '</body></html>'
}

// The page a pop-out shows when the server answered its page with an HTTP
// error (main.js wireWindow; the main window shows offline.html's
// "server-error" state instead). `info`: loaderror.describe's { status, text,
// said, port } plus `log`, where the server's log is. Everything that came
// from the server is HTML-escaped here — never put in raw. Same look and
// draggable top strip as offlinePage. Retry asks main to load the page now
// (`mfdiag.action('retry-load')`); main also probes in the background and
// loads it by itself once the server answers properly.
function errorPage (title, info) {
  const t = escapeHtml(displayName(title))
  const i = info || {}
  const status = escapeHtml(String(i.status || '') + (i.text ? ' ' + i.text : ''))
  const said = i.said ? '<pre id="said">' + escapeHtml(i.said) + '</pre>' : ''
  const port = i.port ? ' on port ' + escapeHtml(i.port) : ''
  const log = i.log ? '<code>' + escapeHtml(i.log) + '</code>' : 'the server log'
  return '<!doctype html><html><head><meta charset="utf-8"><title>' + t + ' — MindFlock</title>' +
    '<style>html,body{margin:0;height:100%;background:#0f1117;color:#d7dae3;' +
    'font:14px system-ui,"Segoe UI",sans-serif}' +
    '#bar{height:40px;-webkit-app-region:drag;display:flex;align-items:center;padding:0 14px;color:#8a90a2}' +
    '#msg{display:flex;flex-direction:column;align-items:center;justify-content:center;' +
    'min-height:calc(100% - 80px);gap:8px;padding:0 24px;box-sizing:border-box;text-align:center}' +
    '#msg h1{font-size:16px;font-weight:600;margin:0}' +
    '#msg p{margin:0;color:#8a90a2;max-width:520px;line-height:1.5}' +
    '#msg small{color:#5c6272;max-width:520px;line-height:1.5}' +
    'code{background:#1e222e;padding:2px 7px;border-radius:6px;color:#d7dae3;font-size:12.5px}' +
    '#said{margin:4px 0;padding:10px 12px;max-width:520px;width:100%;box-sizing:border-box;max-height:160px;' +
    'overflow-y:auto;background:#14171f;border:1px solid #5a2a2e;border-radius:8px;text-align:left;' +
    'white-space:pre-wrap;word-break:break-word;font:11.5px/1.5 ui-monospace,Menlo,Consolas,monospace;color:#8a90a2}' +
    'button{margin-top:6px;padding:9px 20px;border:0;border-radius:8px;background:#7d56f4;color:#fff;' +
    'cursor:pointer;font:600 13px system-ui,"Segoe UI",sans-serif}button:hover{background:#8f6cf6}' +
    'button:disabled{opacity:.6;cursor:default}</style></head><body><div id="bar">' + t + '</div>' +
    '<div id="msg"><h1>MindFlock’s server answered with an error</h1>' +
    '<p><code>' + status + '</code></p>' +
    '<p>The server sent back an error instead of this session. It can be a fault in the engine, ' +
    'a damaged or out-of-date install, or another program answering' + port + '.</p>' +
    (said ? '<small>What the server said:</small>' + said : '') +
    '<button id="retry">Retry</button>' +
    '<small>This window keeps trying by itself and opens the session as soon as the server answers properly.</small>' +
    '<small>The full error is in ' + log + ' (Settings → System logs in the main window, once MindFlock opens). ' +
    'Ctrl+Shift+O opens the app’s own log folder.</small></div>' +
    '<script>(function(){var b=document.getElementById("retry");b.addEventListener("click",function(){' +
    'if(b.disabled||!window.mfdiag)return;b.disabled=true;b.textContent="Retrying…";' +
    'Promise.resolve(window.mfdiag.action("retry-load")).catch(function(){}).then(function(){' +
    'setTimeout(function(){b.disabled=false;b.textContent="Retry"},1600)})})})()</script>' +
    '</body></html>'
}

// A rectangle moved and sized so all of it is on `wa` (a display's work
// area), no smaller than `min`. A missing size is the default; a missing
// place is the middle of the work area.
function clampToWorkArea (b, wa, min) {
  const m = min || MIN_SIZE
  const r = b || {}
  const width = clamp(Math.round(finite(r.width) && r.width > 0 ? r.width : DEFAULT_SIZE.width),
    m.width, Math.max(m.width, wa.width))
  const height = clamp(Math.round(finite(r.height) && r.height > 0 ? r.height : DEFAULT_SIZE.height),
    m.height, Math.max(m.height, wa.height))
  const x0 = finite(r.x) ? Math.round(r.x) : wa.x + Math.round((wa.width - width) / 2)
  const y0 = finite(r.y) ? Math.round(r.y) : wa.y + Math.round((wa.height - height) / 2)
  // A window wider than the work area (only when min is) keeps its left edge on it.
  const x = clamp(x0, wa.x, Math.max(wa.x, wa.x + wa.width - width))
  const y = clamp(y0, wa.y, Math.max(wa.y, wa.y + wa.height - height))
  return { x, y, width, height }
}

// Where a new pop-out opens. `o` is the page's {x?, y?, width?, height?}:
// x/y the screen point for its top-left (a drag's event.screenX/Y). Without
// them it opens under `cursor`, its header beneath the pointer. `workAreaAt`
// maps a point to the work area of the display nearest it.
function placeNew (o, cursor, workAreaAt) {
  const r = o || {}
  const width = finite(r.width) && r.width > 0 ? r.width : DEFAULT_SIZE.width
  const height = finite(r.height) && r.height > 0 ? r.height : DEFAULT_SIZE.height
  let pt
  let x
  let y
  if (finite(r.x) && finite(r.y)) {
    pt = { x: Math.round(r.x), y: Math.round(r.y) }
    x = pt.x
    y = pt.y
  } else {
    const c = cursor && finite(cursor.x) && finite(cursor.y) ? cursor : { x: 0, y: 0 }
    pt = { x: Math.round(c.x), y: Math.round(c.y) }
    x = pt.x - Math.round(width / 2)
    y = pt.y - 20
  }
  return clampToWorkArea({ x, y, width, height }, workAreaAt(pt))
}

// Enough of `b` on one of `displays` to grab its title strip: 64px each way
// (main.js restorableBounds uses the same rule for the main window).
function onSomeDisplay (b, displays) {
  return (displays || []).some((d) => {
    const a = d && (d.workArea || d.bounds)
    if (!a) return false
    const ix = Math.min(b.x + b.width, a.x + a.width) - Math.max(b.x, a.x)
    const iy = Math.min(b.y + b.height, a.y + a.height) - Math.max(b.y, a.y)
    return ix >= 64 && iy >= 64
  })
}

// A display's id as window-state.json keeps it (Electron's are numbers).
function cleanDisplayId (id) {
  return (typeof id === 'number' && Number.isFinite(id)) || (typeof id === 'string' && id !== '' && id.length <= 64)
    ? id
    : null
}

// The work area of the display with `id`, when it is connected.
function workAreaOf (id, displays) {
  if (id == null) return null
  const d = (displays || []).find((x) => x && x.id === id)
  return d ? (d.workArea || d.bounds || null) : null
}

// `b` moved onto `wa` keeping its size: where it was relative to the display it
// left would be a guess, so it is centred (a window lost off the edge of a
// re-arranged display comes back whole).
function centredOn (b, wa) {
  return clampToWorkArea({ width: b.width, height: b.height }, wa)
}

// Where a saved pop-out comes back. In order:
//   1. its own place, while enough of that is on a connected display;
//   2. the display it was on (`displayId`), when that is still connected but
//      its place is no longer on it (the displays were re-arranged, or the
//      resolution changed): centred there;
//   3. the PRIMARY display (`primary`, its work area): its display is gone.
// Without `primary` (an older caller) the display nearest its centre stands
// in. Returns { bounds, maximized }.
function restorePlacement (entry, displays, workAreaAt, primary) {
  const b = entry && entry.bounds
  const maximized = !!(entry && entry.maximized)
  const own = cleanDisplayId(entry && entry.displayId)
  if (b && [b.x, b.y, b.width, b.height].every(finite)) {
    const sized = {
      x: Math.round(b.x),
      y: Math.round(b.y),
      width: Math.max(MIN_SIZE.width, Math.round(b.width)),
      height: Math.max(MIN_SIZE.height, Math.round(b.height)),
    }
    if (onSomeDisplay(sized, displays)) return { bounds: sized, maximized }
    const ownWa = workAreaOf(own, displays)
    if (ownWa) return { bounds: centredOn(sized, ownWa), maximized }
    if (primary) return { bounds: centredOn(sized, primary), maximized }
    const centre = { x: Math.round(sized.x + sized.width / 2), y: Math.round(sized.y + sized.height / 2) }
    return { bounds: clampToWorkArea(sized, workAreaAt(centre)), maximized }
  }
  const wa = workAreaOf(own, displays) || primary || workAreaAt({ x: 0, y: 0 })
  return { bounds: clampToWorkArea({}, wa), maximized }
}

// A display was unplugged while pop-outs are open: the new bounds for one at
// `b` that is no longer on any display — centred on the primary one — or null
// when it is still reachable (the OS left it on a connected display).
function rescuePlacement (b, displays, primary) {
  if (!b || ![b.x, b.y, b.width, b.height].every(finite) || !primary) return null
  if (onSomeDisplay(b, displays)) return null
  return centredOn(b, primary)
}

// --- the saved list ----------------------------------------------------------

function cleanBounds (b) {
  if (!b || typeof b !== 'object') return null
  const r = { x: b.x, y: b.y, width: b.width, height: b.height }
  return Object.values(r).every(finite) ? r : null
}

// One saved entry. `displayId` (the display it was on) only when known.
function entryOf (title, bounds, maximized, displayId) {
  const e = { title, bounds: cleanBounds(bounds), maximized: !!maximized }
  const id = cleanDisplayId(displayId)
  if (id != null) e.displayId = id
  return e
}

// What window-state.json's `popouts` holds, made safe to act on: entries with
// a title, one per title, at most MAX_SAVED.
function savedPopouts (raw) {
  const out = []
  const seen = new Set()
  for (const e of Array.isArray(raw) ? raw : []) {
    if (!e || !isTitle(e.title) || seen.has(e.title)) continue
    seen.add(e.title)
    out.push(entryOf(e.title, e.bounds, e.maximized, e.displayId))
    if (out.length >= MAX_SAVED) break
  }
  return out
}

// The list with `entry` in it (replacing its title's old entry, in place).
function upsertSaved (list, entry) {
  const i = list.findIndex((e) => e.title === entry.title)
  if (i < 0) return list.concat([entry])
  const next = list.slice()
  next[i] = entry
  return next
}

function removeSaved (list, title) {
  return list.filter((e) => e.title !== title)
}

// The list with `from`'s entry now `to`'s (a `to` already there gives way).
function renameSaved (list, from, to) {
  return list.filter((e) => e.title !== to).map((e) => (e.title === from ? Object.assign({}, e, { title: to }) : e))
}

// --- the registry ------------------------------------------------------------

// deps:
//   create(title, { bounds, maximized, restored }) -> window   build + wire one
//   boundsOf(window) -> { bounds, maximized, displayId? } | null its place now
//   write(savedList)                                           persist it
//   changed(titles)                                            tell every window
//   retitle(window, title)                                     the OS title
//   timers: { setTimeout, clearTimeout }                       (tests)
// A window here needs on('closed', fn), close(), focus(), show(),
// isMinimized(), restore(), isDestroyed().
function createRegistry (deps) {
  const timers = deps.timers || { setTimeout, clearTimeout }
  const wins = new Map()   // title -> window
  let saved = []           // [{ title, bounds, maximized }]
  let keep = false         // closing for a quit: leave the saved list alone
  let saveTimer = null

  const live = (w) => !!w && !(w.isDestroyed && w.isDestroyed())
  const titles = () => [...wins.keys()]
  const titleOf = (w) => {
    for (const [t, x] of wins) if (x === w) return t
    return null
  }

  // Refresh each open pop-out's saved place, then write the list.
  function saveNow () {
    if (saveTimer) { timers.clearTimeout(saveTimer); saveTimer = null }
    for (const [t, w] of wins) {
      if (!live(w)) continue
      let at = null
      try { at = deps.boundsOf(w) } catch (e) { at = null }
      if (at && at.bounds) {
        saved = upsertSaved(saved, entryOf(t, at.bounds, at.maximized, at.displayId))
      }
    }
    try { deps.write(saved.map((e) => Object.assign({}, e))) } catch (e) { /* best effort */ }
  }

  function saveSoon () {
    if (saveTimer) timers.clearTimeout(saveTimer)
    saveTimer = timers.setTimeout(() => { saveTimer = null; saveNow() }, SAVE_DEBOUNCE_MS)
  }

  function announce () {
    try { deps.changed(titles()) } catch (e) { /* a window mid-teardown */ }
  }

  function focus (title) {
    const w = wins.get(title)
    if (!live(w)) return false
    if (w.isMinimized()) w.restore()
    w.show()
    w.focus()
    return true
  }

  // Build the window for `title` and track it until it closes.
  function spawn (title, place) {
    const w = deps.create(title, place)
    wins.set(title, w)
    w.on('closed', () => {
      const t = titleOf(w)
      if (t == null) return
      wins.delete(t)
      if (!keep) {
        saved = removeSaved(saved, t)
        saveNow()
      }
      announce()
    })
    return w
  }

  return {
    // The saved list read at launch. Ignored once windows are open (a second
    // main window on macOS must not reset what this run knows).
    load (raw) {
      if (wins.size) return
      saved = savedPopouts(raw)
    },
    saved: () => saved.map((e) => Object.assign({}, e)),
    list: titles,
    has: (title) => wins.has(title),
    get: (title) => wins.get(title) || null,
    titleOf,
    focus,

    // Open `title` at `bounds` (or focus it when it is out already).
    open (title, bounds) {
      if (!isTitle(title)) return false
      if (wins.has(title)) return focus(title)
      if (keep) return false
      try {
        spawn(title, { bounds, maximized: false, restored: false })
      } catch (e) {
        return false
      }
      saved = upsertSaved(saved, entryOf(title, bounds, false))
      saveNow()
      announce()
      return true
    },

    // The person docked it back: close it, and forget its place.
    close (title) {
      if (!isTitle(title)) return false
      saved = removeSaved(saved, title)
      const w = wins.get(title)
      if (!live(w)) {
        saveNow()
        return false
      }
      w.close()
      return true
    },

    // The session was renamed: re-key the window and its saved place. The
    // page follows the rename itself, so nothing reloads.
    rename (from, to) {
      if (!isTitle(from) || !isTitle(to) || from === to || wins.has(to)) return false
      saved = renameSaved(saved, from, to)
      const w = wins.get(from)
      if (w) {
        wins.delete(from)
        wins.set(to, w)
        try { deps.retitle(w, to) } catch (e) { /* closing */ }
      }
      saveNow()
      if (w) announce()
      return !!w
    },

    // A pop-out moved, resized, maximized or restored.
    moved () { saveSoon() },

    // Reopen every saved pop-out not open already. `place(entry)` gives its
    // { bounds, maximized }.
    restore (place) {
      let n = 0
      for (const e of saved.slice()) {
        if (wins.has(e.title) || keep) continue
        try {
          const at = place(e)
          spawn(e.title, { bounds: at.bounds, maximized: !!at.maximized, restored: true })
          n++
        } catch (err) { /* that one stays saved for next time */ }
      }
      if (n) announce()
      return n
    },

    // The app is quitting (or the main window closed): save where each one
    // is, and from here on a closing pop-out stays in the saved list.
    keepAll () {
      if (!keep) saveNow()
      keep = true
    },

    // The main window closed: every pop-out goes with it, and comes back at
    // the next launch.
    closeAll () {
      this.keepAll()
      for (const w of [...wins.values()]) if (live(w)) w.close()
    },

    // Write any pending move now.
    flush () { if (saveTimer) saveNow() },

    // Every open pop-out window, with its key (a display went away: main.js
    // moves the ones left off-screen).
    windows: () => [...wins.entries()].filter(([, w]) => live(w)).map(([title, w]) => ({ title, win: w })),
  }
}

module.exports = {
  DEFAULT_SIZE,
  MIN_SIZE,
  POPOUT_PARAM,
  VIEW_PARAM,
  VIEW_PREFIX,
  VIEWS,
  MAX_SAVED,
  SAVE_DEBOUNCE_MS,
  isTitle,
  viewOf,
  displayName,
  popoutUrl,
  windowTitle,
  offlinePage,
  errorPage,
  clampToWorkArea,
  placeNew,
  restorePlacement,
  rescuePlacement,
  savedPopouts,
  upsertSaved,
  removeSaved,
  renameSaved,
  createRegistry,
}
