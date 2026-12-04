'use strict'
// A window's page answering with an HTTP error: which loads count, what the
// pages show of it (escaped), and the background probe's verdict.
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

const le = require('../loaderror')
const pop = require('../popouts')

const root = path.join(__dirname, '..')
const mainJs = fs.readFileSync(path.join(root, 'main.js'), 'utf8')
const pkg = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'))

const APP = 'http://localhost:8765'

test('a 5xx for the app page, or a pop-out, counts', () => {
  for (const code of [500, 502, 503, 504, 599]) {
    assert.equal(le.isServerErrorLoad(APP + '/', code, APP), true, String(code))
    assert.equal(le.isServerErrorLoad(APP + '/?popout=api%20work', code, APP), true, 'pop-out ' + code)
    assert.equal(le.isServerErrorLoad(APP + '/?setup=1#join=abc', code, APP), true, 'setup ' + code)
  }
  // Any same-origin path: a 5xx is never a page meant for the person.
  assert.equal(le.isServerErrorLoad(APP + '/some/page', 500, APP), true)
})

test('a 404 counts only for the app page itself', () => {
  assert.equal(le.isServerErrorLoad(APP + '/', 404, APP), true)
  assert.equal(le.isServerErrorLoad(APP + '/?popout=x', 404, APP), true)
  assert.equal(le.isServerErrorLoad(APP, 404, APP + '/'), true)
  assert.equal(le.isServerErrorLoad(APP + '/docs/x', 404, APP), false)
  // An app URL with a path: its own root is the app page.
  assert.equal(le.isServerErrorLoad('http://h:9/mf/?popout=x', 404, 'http://h:9/mf'), true)
  assert.equal(le.isServerErrorLoad('http://h:9/', 404, 'http://h:9/mf'), false)
})

test('success, redirects, access gates and other 4xx are left alone', () => {
  for (const code of [200, 204, 301, 302, 304, 400, 401, 403, 405, 429, 600]) {
    assert.equal(le.isServerErrorLoad(APP + '/', code, APP), false, String(code))
  }
})

test('non-HTTP loads and other origins never count', () => {
  assert.equal(le.isServerErrorLoad('file:///app/offline.html?error=500', -1, APP), false)
  assert.equal(le.isServerErrorLoad('data:text/html,hi', -1, APP), false)
  assert.equal(le.isServerErrorLoad('http://localhost:9000/', 500, APP), false)
  assert.equal(le.isServerErrorLoad('https://localhost:8765/', 500, APP), false)
  assert.equal(le.isServerErrorLoad('https://example.com/', 500, APP), false)
  assert.equal(le.isServerErrorLoad('not a url', 500, APP), false)
  assert.equal(le.isServerErrorLoad(APP + '/', 500, 'not a url'), false)
  assert.equal(le.isServerErrorLoad(APP + '/', '500', APP), false)
  assert.equal(le.isServerErrorLoad(APP + '/', undefined, APP), false)
})

test('excerpt: plain, folded, capped', () => {
  assert.equal(le.excerpt('  Internal Server Error \n'), 'Internal Server Error')
  assert.equal(le.excerpt('a\r\n\r\n\r\n   b\t\tc'), 'a\nb c')
  assert.equal(le.excerpt('x\u0000y\u001bz'), 'x y z')
  assert.equal(le.excerpt(null), '')
  assert.equal(le.excerpt({ toString: () => 'no' }), '')
  const long = le.excerpt('y'.repeat(5000))
  assert.equal(long.length, le.EXCERPT_MAX + 1)
  assert.ok(long.endsWith('…'))
  assert.equal(le.excerpt('abcdef', 3), 'abc…')
  // Markup stays text: escaping is the page's job, and nothing is stripped.
  assert.equal(le.excerpt('<b>boom</b>'), '<b>boom</b>')
})

test('describe: status, status text, what it said (unless it only repeats the status)', () => {
  assert.deepEqual(le.describe(500, 'Internal Server Error', 'Internal Server Error', APP),
    { status: 500, text: 'Internal Server Error', said: '', port: '8765' })
  assert.deepEqual(le.describe(500, 'Internal Server Error', '500 internal  server error', APP).said, '')
  const d = le.describe(502, 'Bad Gateway', '{"error":"boom","detail":"ValueError: x"}', 'https://mf.example')
  assert.equal(d.said, '{"error":"boom","detail":"ValueError: x"}')
  assert.equal(d.port, '443')
  assert.equal(le.describe(503, 'Service\nUnavailable\u0000', '', 'http://h').text, 'Service Unavailable')
  assert.equal(le.describe(503, '', '', 'http://h').port, '80')
  assert.equal(le.statusLine(500, 'Internal Server Error'), '500 Internal Server Error')
  assert.equal(le.statusLine(404, ''), '404')
})

test("errorQuery: offline.html's server-error parameters, all strings", () => {
  const info = le.describe(500, 'Internal Server Error', 'Traceback: boom', APP)
  assert.deepEqual(le.errorQuery(info, '~/.mindflock/desktop-server.log'), {
    error: '500', text: 'Internal Server Error', port: '8765', said: 'Traceback: boom',
    log: '~/.mindflock/desktop-server.log',
  })
  const bare = le.errorQuery(le.describe(500, 'Internal Server Error', 'Internal Server Error', APP))
  assert.equal('said' in bare, false)
  assert.equal('log' in bare, false)
})

test('afterProbe: load once it answers properly or not at all, else wait', () => {
  assert.equal(le.afterProbe(200), 'load')
  assert.equal(le.afterProbe(302), 'load')
  assert.equal(le.afterProbe(401), 'load')   // a gate: the real load shows it
  assert.equal(le.afterProbe(0), 'load')     // nothing answers: the offline page takes over
  assert.equal(le.afterProbe(undefined), 'load')
  assert.equal(le.afterProbe(500), 'wait')
  assert.equal(le.afterProbe(503), 'wait')
  assert.equal(le.afterProbe(404), 'wait')   // the probe asks for the app page
})

test("READ_BODY_JS returns the page's text, capped, without the shell's own – □ ✕", () => {
  const run = (doc) => vm.runInNewContext(le.READ_BODY_JS, { document: doc, String })
  const elem = (id, innerText) => ({ nodeType: 1, id, innerText })
  const body = (...childNodes) => ({ body: { childNodes } })
  // A text/plain error: Chromium's <pre>, plus the injected title-bar buttons.
  assert.equal(le.excerpt(run(body(elem('', 'Internal Server Error'), elem('mf-winctl', '–\n□\n✕')))),
    'Internal Server Error')
  assert.equal(le.excerpt(run(body({ nodeType: 3, textContent: 'loose ' }, elem('', 'a'), elem('mf-toast-stack', 'Update'), elem('x', 'b')))),
    'loose a\nb')
  // A script's or style's source is not something the server "said".
  assert.equal(le.excerpt(run(body(elem('', 'Traceback'), { nodeType: 1, tagName: 'SCRIPT', id: '', innerText: 'x()' },
    { nodeType: 1, tagName: 'STYLE', id: '', innerText: 'p{}' }))), 'Traceback')
  assert.equal(run({ body: null, documentElement: { textContent: 'raw' } }), 'raw')
  assert.equal(run(body(elem('', 'z'.repeat(9000)))).length, 4000)
  assert.equal(run({ get body () { throw new Error('gone') } }), '')
})

test("the pop-out's error page escapes everything the server sent", () => {
  const evil = '<script>alert(1)</script><img src=x onerror=alert(2)>"\'&'
  const html = pop.errorPage('a <b> title', {
    status: 500, text: 'Internal <Server> Error', said: evil, port: '8765', log: '~/x<y>.log',
  })
  assert.ok(!html.includes('<script>alert(1)'))
  assert.ok(!html.includes('<img src=x'))
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;&lt;img src=x onerror=alert(2)&gt;&quot;&#39;&amp;'))
  assert.ok(html.includes('500 Internal &lt;Server&gt; Error'))
  assert.ok(html.includes('a &lt;b&gt; title'))
  assert.ok(html.includes('~/x&lt;y&gt;.log'))
  // Its one script is ours: Retry asks main to load the page now.
  assert.equal(html.split('<script>').length, 2)
  assert.match(html, /mfdiag\.action\("retry-load"\)/)
  const script = /<script>([\s\S]*?)<\/script>/.exec(html)[1]
  assert.doesNotThrow(() => new vm.Script(script))
})

test("the pop-out's error page: what happened, Retry, where the log is, draggable strip", () => {
  const html = pop.errorPage('api', { status: 503, text: 'Service Unavailable', said: '', port: '8765', log: '~/.mindflock/desktop-server.log' })
  assert.match(html, /MindFlock’s server answered with an error/)
  assert.match(html, /<code>503 Service Unavailable<\/code>/)
  assert.match(html, /on port 8765/)
  assert.match(html, /<button id="retry">Retry<\/button>/)
  assert.match(html, /keeps trying by itself/)
  assert.match(html, /<code>~\/\.mindflock\/desktop-server\.log<\/code>/)
  assert.match(html, /Settings → System logs/)
  assert.match(html, /#bar\{height:40px;-webkit-app-region:drag/)
  assert.ok(!html.includes('id="said"'), 'nothing said → no excerpt box')
  assert.match(pop.errorPage('api', { status: 500, said: 'boom' }), /<pre id="said">boom<\/pre>/)
  assert.match(pop.errorPage('api', {}), /the server log/)
})

test('main.js: Retry reaches the sending window, and the main page keeps its diagnostics', () => {
  const action = mainJs.slice(mainJs.indexOf("ipcMain.handle('diag:action'"))
  assert.match(action, /case 'retry-load': \{\s*const reload = _e && _e\.sender \? pageLoaders\.get\(_e\.sender\) : null/)
  assert.match(mainJs, /win\.loadFile\(OFFLINE_FILE, \{ query: le\.errorQuery\(info, serverLogLabel\(\)\) \}\)/)
  // The plain offline page still replaces the server-error state of the same file.
  assert.match(mainJs, /!\/\[\?&\]error=\/\.test\(cur\)\) return/)
  // An HTTP error is not the app having loaded (no first-launch, sign-in or pop-out restore).
  assert.match(mainJs, /if \(mainWire\.servedError\(\)\) \{\s*serverStart\.answered = true\s*return/)
  assert.match(mainJs, /if \(pw\.isDestroyed\(\) \|\| wire\.servedError\(\)\) return/)
  // The probe never reloads a still-failing page, and settles at RETRY_MS.
  assert.match(mainJs, /probeDelay = Math\.min\(RETRY_MS, probeDelay \* 2\)/)
  assert.match(mainJs, /if \(le\.afterProbe\(status\) === 'load'\)/)
})

test('the packaged app ships loaderror.js', () => {
  assert.ok(pkg.build.files.includes('loaderror.js'))
})
