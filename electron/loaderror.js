'use strict'
// A window's own page answered with an HTTP error (pure helpers, no Electron;
// tests in test/loaderror.test.js).
//
// For Electron an error RESPONSE is a successful load: did-fail-load never
// fires, so without this a 500 sat in the window as the server's raw text
// ("Internal Server Error" on a dark page, no way forward). main.js watches
// each window's main-frame navigations (did-navigate carries the status),
// swaps an error document for a MindFlock page that says what happened, and
// probes the page in the background until it answers properly
// (wireWindow, offline.html's "server-error" state, popouts.errorPage).
//
// Which loads count, and why:
//   - main frame only (did-navigate is main-frame only), to the app's origin:
//     the web UI handles its own XHR/subresource errors, and other origins
//     never load in these windows (the navigation guard).
//   - any 5xx: the server, or whatever answers on its port, failed.
//   - 404 for the app page itself (the root the windows load, `/` and
//     `/?popout=…`): a real MindFlock server always serves its UI there, so a
//     404 means another program on the port or an install without its UI.
//     A 404 on some other same-origin path is left alone.
//   - never 401/403 and other 4xx: an access gate (the engine's, a proxy's in
//     front of a remote MINDFLOCK_URL) can answer with a page meant for the
//     person, and the shell's sign-in hand-off has to see it.

// Characters of the server's own words the page shows (and main.log keeps).
const EXCERPT_MAX = 600
// Read in the page, before it is swapped out: the visible text of whatever
// the server sent (a plain-text body, a JSON error, an HTML error page),
// minus what the shell itself put in it (#mf-winctl's – □ ✕, the update
// toast: every injected element's id starts with "mf-") and the source of
// its scripts and styles. Capped there too,
// so a huge page never crosses the IPC.
const READ_BODY_JS = '(function(){try{var d=document,b=d.body,t="";' +
  'if(b){for(var i=0;i<b.childNodes.length;i++){var n=b.childNodes[i];' +
  'if(n.nodeType===1){if(/^mf-/.test(n.id||"")||/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(n.tagName||""))continue;t+=n.innerText||"";t+="\\n"}' +
  'else if(n.nodeType===3){t+=n.textContent}}}' +
  'else if(d.documentElement){t=d.documentElement.textContent}' +
  'return String(t||"").slice(0,4000)}catch(e){return ""}})()'

const rootPath = (p) => String(p || '/').replace(/\/+$/, '') || '/'

// Whether an HTTP status is one this shell replaces. `atRoot`: the URL is the
// app page itself (only there is a 404 an error).
function isErrorStatus (code, atRoot) {
  if (!Number.isInteger(code)) return false
  if (code >= 500 && code <= 599) return true
  return !!atRoot && code === 404
}

// did-navigate's (url, httpResponseCode) for a main-frame load: is it the
// app's server answering with an error? `appUrl` is the URL the main window
// loads (its origin and path; pop-outs load the same path).
function isServerErrorLoad (url, code, appUrl) {
  if (!Number.isInteger(code) || code < 400) return false   // -1: not HTTP
  let u
  let app
  try {
    u = new URL(url)
    app = new URL(appUrl)
  } catch (e) {
    return false
  }
  if (u.origin !== app.origin) return false
  return isErrorStatus(code, rootPath(u.pathname) === rootPath(app.pathname))
}

// One line, no control characters, bounded — for anything the server sent
// that ends up in a page or a log line.
function oneLine (s, max) {
  const t = String(s == null ? '' : s).replace(/[\u0000-\u001f\u007f]+/g, ' ').replace(/\s+/g, ' ').trim()
  return t.length > max ? t.slice(0, max).trimEnd() + '…' : t
}

// What the page shows of the server's own words: plain text (callers set it
// as textContent or HTML-escape it — never as markup), blank lines and runs
// of spaces folded, capped at `max` characters.
function excerpt (raw, max) {
  const cap = Number.isInteger(max) && max > 0 ? max : EXCERPT_MAX
  let s = typeof raw === 'string' ? raw : ''
  s = s.replace(/\r\n?/g, '\n')
    .replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, ' ')
    .replace(/[ \t]+/g, ' ')
    .replace(/ *\n[\s]*/g, '\n')
    .trim()
  if (s.length > cap) s = s.slice(0, cap).trimEnd() + '…'
  return s
}

// "500 Internal Server Error" (the status text the server sent, if any).
function statusLine (code, text) {
  const t = oneLine(text, 80)
  return String(code) + (t ? ' ' + t : '')
}

// The port the app talks to, for "another program on port …".
function portOf (appUrl) {
  try {
    const u = new URL(appUrl)
    return u.port || (u.protocol === 'https:' ? '443' : '80')
  } catch (e) {
    return ''
  }
}

// Everything an error page needs, from the failed load: { status, text,
// said, port }. `said` is '' when it only repeats the status text (a bare
// "Internal Server Error" body).
function describe (code, statusText, body, appUrl) {
  const text = oneLine(statusText, 80)
  let said = excerpt(body)
  const norm = (s) => s.toLowerCase().replace(/\s+/g, ' ').trim()
  if (said && (norm(said) === norm(text) || norm(said) === norm(statusLine(code, text)))) said = ''
  return { status: code, text, said, port: portOf(appUrl) }
}

// offline.html's query for its "server-error" state (main.js loadFile's
// `query`). Values are plain strings; the page sets them as textContent.
// `log` names where the server's own log is.
function errorQuery (info, log) {
  const q = { error: String(info.status), text: info.text || '', port: info.port || '' }
  if (info.said) q.said = info.said
  if (log) q.log = String(log)
  return q
}

// After a background probe of the page answered `status` (0 = no answer):
// 'load' the real page (it answers properly now, or nothing answers and the
// normal load fails into the offline page and its retry loop), or 'wait'
// (still an error: probe again at the backoff interval, no reload).
function afterProbe (status) {
  if (!Number.isInteger(status) || status <= 0) return 'load'
  return isErrorStatus(status, true) ? 'wait' : 'load'
}

module.exports = {
  EXCERPT_MAX,
  READ_BODY_JS,
  isErrorStatus,
  isServerErrorLoad,
  oneLine,
  excerpt,
  statusLine,
  portOf,
  describe,
  errorQuery,
  afterProbe,
}
