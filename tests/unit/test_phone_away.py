"""While you were away on the phone's Home (T-183, SPEC §6.4.1, §11): the
desktop's four numbers above the Needs you block, each the length of the
rows it lists, each opening its filter; ✕ puts it away. Run under node in
test_phone_shell's small fake DOM."""

from __future__ import annotations

import json
import time

from tests.unit.test_phone_shell import ROWS, home_run, needs_node

H = 3600
T0 = int(time.time()) - 20 * H


def row(card, session, short="Ready to review"):
    return {
        "card": card,
        "session": session,
        "subject": session,
        "short": short,
        "glyph": "",
        "at": T0 + H,
    }


DECISIONS = {"count": 5, "counts": {"blocked": 2, "trouble": 1, "to_check": 2}}
AWAY = {
    "away": True,
    "id": str(T0),
    "start": T0,
    "end": T0 + 18 * H + 20 * 60,
    "back": True,
    "finished": {"count": 2, "rows": [row("c5", "api-auth"), row("", "usage")]},
    "stopped": {"count": 1, "rows": [row("c4", "db", "Agent closed")]},
    "need": {"count": 5, "oldest": T0 - 9 * H},
    "running": {"count": 1, "rows": [row("", "api-auth", "Working")]},
}


def run(away, then: str):
    return home_run(
        "const store = {};\n"
        "global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };\n"
        "const loop = new Node('nav'), status = new Node('div'), list = new Node('div');\n"
        "const opened = [];\n"
        "H.mount({ loop, status, list }, { name: (t) => t, open: (t) => opened.push(t), changed: () => {} });\n"
        "const reads = [];\n"
        "global.fetch = (u) => { reads.push(u); return Promise.resolve({ ok: true, json: () => Promise.resolve("
        f"u === '/api/decisions' ? {json.dumps(DECISIONS)} : u === '/api/away' ? {json.dumps(away)} : {{}}) }}); }};\n"
        "H.refresh(true);\n"
        "setTimeout(() => {\n"
        f"  const M = {{ loaded: true, settling: false, rows: {json.dumps(ROWS)}, incoming: null }};\n"
        "  H.paint(M, true);\n"
        "  const strip = () => all(list, cls('v1-away'))[0];\n"
        "  const nums = () => all(list, cls('v1-away-n')).map((b) => b.textContent);\n"
        "  const top = () => list.childNodes.map((c) => c.className);\n"
        + then
        + "\n}, 20);\n"
    )


@needs_node
def test_the_strip_leads_home_with_the_four_numbers_above_the_block():
    got = run(
        AWAY,
        "process.stdout.write(JSON.stringify({ reads, top: top(), nums: nums(),"
        " head: all(strip(), cls('v1-away-t'))[0].textContent }));",
    )
    assert "/api/away" in got["reads"]
    assert got["top"][:2] == ["v1-away", "v1-block"]
    assert got["head"] == "While you were away18 h 20 min"
    assert got["nums"] == [
        "2 finished",
        "1 stopped or failed",
        "5 need you \u00b7 oldest 1 d",
        "1 still running",
    ]


@needs_node
def test_each_number_lists_exactly_its_rows_and_open_goes_there():
    got = run(
        AWAY,
        "const out = {};\n"
        "for (const f of ['finished', 'stopped', 'running']) {\n"
        "  H.show('home');\n"
        "  const b = all(list, (n) => n.getAttribute && n.getAttribute('data-away') === f)[0];\n"
        "  const n = Number(all(b, (x) => x.tagName === 'B')[0].textContent);\n"
        "  b.fire('click');\n"
        "  const rows = all(list, cls('v1-away-row'));\n"
        "  out[f] = { n, rows: rows.map((r) => r.getAttribute('data-session')), view: H.view() };\n"
        "}\n"
        "all(list, cls('v1-away-open'))[0].fire('click');\n"
        "out.opened = opened;\n"
        "H.show('home');\n"
        "all(list, (n) => n.getAttribute && n.getAttribute('data-away') === 'need')[0].fire('click');\n"
        "out.needView = H.view();\n"
        "process.stdout.write(JSON.stringify(out));",
    )
    assert got["finished"] == {"n": 2, "rows": ["api-auth", "usage"], "view": "away"}
    assert got["stopped"] == {"n": 1, "rows": ["db"], "view": "away"}
    assert got["running"] == {"n": 1, "rows": ["api-auth"], "view": "away"}
    # A plain row's Open opens the session (no stack on this page).
    assert got["opened"] == ["api-auth"]
    # Need you is the whole list: the stack, or the Needs you list without it.
    assert got["needView"] == "needs"


@needs_node
def test_a_number_its_rows_do_not_hold_is_never_shown():
    lying = dict(AWAY, stopped={"count": 9, "rows": [row("c4", "db")]})
    got = run(lying, "process.stdout.write(JSON.stringify(nums()));")
    assert got[1] == "1 stopped or failed"


@needs_node
def test_the_x_puts_it_away_and_no_absence_is_no_strip():
    got = run(
        AWAY,
        "all(strip(), cls('v1-away-x'))[0].fire('click');\n"
        "H.paint(M, true);\n"
        "process.stdout.write(JSON.stringify({ top: top(), kept: store }));",
    )
    assert "v1-away" not in got["top"]
    assert got["kept"] == {"mf.away.putAway": str(T0)}
    got = run({"away": False}, "process.stdout.write(JSON.stringify(top()));")
    assert "v1-away" not in got and got[0] == "v1-block"


def test_only_the_persons_own_input_says_they_are_here():
    from tests.unit.test_phone_shell import HOME

    src = HOME.read_text()
    assert "ev.isTrusted !== true" in src
    assert '["keydown", "pointerdown", "touchstart", "wheel"]' in src
    assert 'fetch("/api/away/here", { method: "POST" })' in src


# Judge 8 daily, finding 1: the strip said "0 still running" while the bar
# said "2 working". The phone's strip counts still running from the same
# session list as its status line, by the same rule (mobile-flock.js bucket):
# a session on another computer and one with no route count too.
INSTS = [
    {"title": "orchestrator", "activity": "working"},
    {"title": "mac-mini::docs-search", "activity": "working", "device": "mac-mini"},
    {
        "title": "nightly-deps",
        "activity": "offline",
        "waiting_for_memory": {"title": "nightly-deps", "position": 1},
    },
    {"title": "theirs", "activity": "working", "peer_share": {"from": "sam"}},
    {"title": "being-made", "activity": "working", "pending": True},
    {"title": "api-docs", "activity": "idle", "sleeping": {"since": 1}},
]


@needs_node
def test_still_running_is_the_status_lines_working_from_the_same_rows():
    stale = dict(AWAY, running={"count": 0, "rows": []})
    got = run(
        stale,
        f"const insts = {json.dumps(INSTS)};\n"
        "const live = Object.assign({}, M, { insts, counts: window.MindFlockFlock.fleetCounts(insts) });\n"
        "H.paint(live, true);\n"
        "const n = nums()[3];\n"
        "all(list, (x) => x.getAttribute && x.getAttribute('data-away') === 'running')[0].fire('click');\n"
        "const rows = all(list, cls('v1-away-row')).map((r) => r.getAttribute('data-session'));\n"
        "process.stdout.write(JSON.stringify({ n, status: status.textContent, rows,"
        " counts: window.MindFlockFlock.fleetCounts(insts) }));",
    )
    assert got["counts"]["working"] == 2
    assert got["n"] == "2 still running"
    assert got["status"].startswith("2 working")
    assert got["rows"] == ["orchestrator", "mac-mini::docs-search"]


@needs_node
def test_homes_thread_gets_the_same_strip_and_its_numbers_leave_home():
    """The phone opens on Home's thread: it shows this strip (awayStrip,
    the same builder), told when the numbers come or ✕ puts them away.
    Need you steps Home aside for the cards; another number closes Home on
    that list."""
    got = run(
        AWAY,
        "const did = [];\n"
        "global.window.MindFlockThread = { paintAway: () => did.push('paint'),"
        " stepAside: () => did.push('aside'), forget: () => did.push('forget'), hide: () => did.push('hide') };\n"
        "global.window.MindFlockStack = { open: () => did.push('cards'), isOpen: () => false };\n"
        "H.refresh(true);\n"
        "setTimeout(() => {\n"
        "  const s = H.awayStrip();\n"
        "  const n = (k) => all(s, cls('v1-away-n')).filter((b) => b.attrs['data-away'] === k)[0];\n"
        "  const told = did.slice(); did.length = 0;\n"
        "  n('need').fire('click'); const need = did.slice(); did.length = 0;\n"
        "  n('finished').fire('click'); const fin = did.slice(); did.length = 0;\n"
        "  all(H.awayStrip(), cls('v1-away-x'))[0].fire('click');\n"
        "  process.stdout.write(JSON.stringify({ cls: s.className, told, need, fin, x: did.slice(), after: H.awayStrip() }));\n"
        "}, 20);",
    )
    assert got["cls"] == "v1-away"
    assert got["need"] == ["aside", "cards"]
    assert got["fin"] == ["forget", "hide"]
    assert got["x"] == ["paint"]
    assert got["after"] is None
