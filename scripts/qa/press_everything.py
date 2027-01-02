#!/usr/bin/env python3
"""Press every control of MindFlock in a sealed scratch app, and write down
what each press did (T-124, ``docs/qa/1.0-ux-sweep.md``).

    uv run --group dev --group web python scripts/qa/press_everything.py \\
        --scenario v1-fleet --width 1440 -o /tmp/press-v1-fleet-1440.json

It boots the scenario with ``scripts/mfpreview`` (own home, own tmux socket,
spare port, stub agent; never the real ``~/.mindflock`` or ports 9000/8765),
or uses one already up (``--url``). In headless Chrome it opens each view,
lists every control by its role (buttons, links, tabs, menu items, switches,
pickers, fields, rows, drag handles), and presses the first of each kind,
each from a fresh load of its view so presses never add up. A press that
opens a menu, a popover or a dialog adds that layer's controls, which are
pressed by opening the layer again (three layers deep). A press that changes
the address adds a view.

For each press it writes what the control says and what happened, and marks:

    a  nothing visible within 200 ms (``ms`` says when, if ever)
    b  an error: a console error, an uncaught exception, a failed request
    d  stuck busy: still disabled / aria-busy / "…ing…" after 4 s
    e  no way back: a layer opened that Escape does not close and that shows
       no Close / Cancel / Back
    f  a menu or drop-down not drawn by ``ui/`` (``.mf-float``), or a
       native ``<select>``

``c`` (something other than its words) and ``g`` (the same action looking
or named differently) need a person's eye; ``--consistency`` lists the
candidates for ``g`` (one name drawn by several classes, one class carrying
several names for the same request).

Nothing leaves the computer: requests that would install, update, restart
the server, sign in, push, open a PR, merge, send feedback or reach a peer
or relay are stopped in the browser and the press is marked
``outward-stopped``; ``window.open`` only records its address; links to
another origin are never followed. Controls that delete or close are pressed
last, in a second pass (``--destructive``), and a toast's Undo is pressed
after them.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

#: Requests that would leave this computer (or change it beyond the scratch
#: home): stopped in the browser, never sent to the scratch server.
OUTWARD = re.compile(
    r"/api/server/restart|/api/self/restart|/api/update/start|/fleet/update"
    r"|/install|/api/setup/agent\b|/api/voice/install-local|/github/(device|token"
    r"|import-gh|git-credential|gh-login)|/api/remote-login|/api/feedback/send"
    r"|/api/peer/|/api/devices/anywhere|/api/guests/|/api/devices/ssh"
    r"|/api/devices/[^/]+/(connect|disconnect)|/api/mobile/push/test|/fleet/invite"
    r"|/fleet/rotate-token|/push-branch|/make-pr|/merge-pr|/ship-now"
    r"|/rebase-remote|/api/tickets/merge|/api/github/|/api/pr-review"
    r"|/api/ide/open|/send-to-device|/api/hub/devices/fetch|/accounts/login"
)

#: Names of controls whose press leaves the computer: pressed up to their
#: confirm step only (the layer they open is listed, its controls are not
#: pressed, but its Cancel/Close is).
OUTWARD_NAME = re.compile(
    r"\b(push|open (a )?pr|pull request|merge|ship|sign ?in|log ?in|install"
    r"|update now|restart (the )?server|restart mindflock|send feedback|invite"
    r"|pair|join|connect github|send to|tunnel|relay)\b",
    re.I,
)
#: Names whose press removes or closes something: second pass only.
DESTRUCTIVE = re.compile(
    r"\b(delete|remove|close session|close (it|this|all|and)|discard|forget"
    r"|erase|reset|sign ?out|log ?out|stop waiting|stop (the |this )?(route|session|agent)"
    r"|kill|clear (all|everything)|throw away|revert|undo all|drop"
    # They move a folder whole (Left over's Put away / Put away all that are
    # safe / Put back, Recently closed's Put away):
    r"|put (it |them )?away|put back"
    # They change the fleet itself (later presses would see another fleet):
    r"|sleep|wake|start (anyway|next anyway|it now|now)|restart|run now|carry on"
    r"|sure, just this once|all good|approve|answer"
    # They add to or reshape a saved route or a running one:
    r"|add a stop|duplicate|float the stops|move (idle sessions )?to|move here|cancel (the |this )?route"
    r"|rename|reset to)\b",
    re.I,
)
#: Names of controls that open a menu, a dialog or a page of more controls:
#: with ``--destructive-only`` these are the only ordinary presses, made to
#: reach the destructive controls inside what they open.
OPENER_NAME = re.compile(
    r"(…|\.\.\.)$|(^|\s)(⋯|•••)$|\b(more|options|menu|settings|customize|recently closed"
    r"|sort|actions|edit|manage|details|open)\b",
    re.I,
)


def is_opener(spec: Dict[str, Any]) -> bool:
    """A control whose press shows more controls (a menu, a dialog, a tab)."""
    if spec.get("haspopup") not in (None, "", "false"):
        return True
    if spec.get("expanded") is not None:
        return True
    if spec.get("role") == "tab":
        return True
    return bool(OPENER_NAME.search(spec.get("name") or ""))


#: A button that is only a way back ("Close" is; "Close session" is not).
JUST_BACK = re.compile(
    r"(close|cancel|back|done|keep( it)?|later|not now|no thanks|dismiss|hide|×|✕|got it)",
    re.I,
)


#: The verb of a confirm step: what actually closes, deletes or stops.
def confirm_verb(kids: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for k in kids:
        if "ui-dlg-verb" in (k.get("cls") or "") and not k.get("disabled"):
            return k
    for k in kids:
        name = k.get("name") or ""
        if (
            k.get("role") in ("button", "menuitem")
            and DESTRUCTIVE.search(name)
            and not JUST_BACK.fullmatch(name.strip())
            and not k.get("disabled")
        ):
            return k
    return None


#: A layer's way back.
BACK_NAME = re.compile(
    r"^(close|cancel|back|done|keep|later|not now|no thanks|dismiss|hide|×|✕|got it)\b",
    re.I,
)

SEL = ", ".join(
    [
        "button",
        "a[href]",
        "[role=button]",
        "[role=link]",
        "[role=tab]",
        "[role=menuitem]",
        "[role=menuitemradio]",
        "[role=menuitemcheckbox]",
        "[role=switch]",
        "[role=checkbox]",
        "[role=radio]",
        "[role=option]",
        "[role=combobox]",
        "[role=treeitem]",
        "[role=slider]",
        "[role=separator][tabindex]",
        "[role=separator][aria-valuenow]",
        "input:not([type=hidden])",
        "select",
        "textarea",
        "[draggable=true]",
        "li[tabindex]",
        "[role=row][tabindex]",
        "[role=article][tabindex]",
    ]
)
#: What counts as a layer (menu, popover, dialog, sheet, toast-like card).
LAYER = (
    "[role=dialog], [role=alertdialog], [aria-modal=true], dialog[open], "
    "[role=menu], [role=listbox], .mf-float, .mf-pop, .ui-dialog, .modal"
)

JS_LIB = r"""
(() => {
  if (window.__qa) return;
  const SEL = %(sel)s, LAYER = %(layer)s;
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity === 0) return false;
    return !el.closest('[hidden], [aria-hidden=true], [inert]');
  };
  const nameOf = (el) => {
    let n = el.getAttribute('aria-label');
    if (!n && el.getAttribute('aria-labelledby')) {
      n = el.getAttribute('aria-labelledby').split(/\s+/).map((id) => {
        const t = document.getElementById(id); return t ? t.textContent : '';
      }).join(' ');
    }
    if (!n && el.labels && el.labels.length) n = el.labels[0].textContent;
    if (!n) n = el.innerText || '';
    if (!n && el.placeholder) n = el.placeholder;
    if (!n && el.title) n = el.title;
    if (!n && el.tagName === 'INPUT' && el.value && el.type !== 'text') n = el.value;
    return (n || '').replace(/\s+/g, ' ').trim().slice(0, 90);
  };
  const roleOf = (el) => {
    const r = el.getAttribute('role'); if (r) return r;
    const t = el.tagName.toLowerCase();
    if (t === 'a') return 'link';
    if (t === 'select') return 'combobox';
    if (t === 'textarea') return 'textbox';
    if (t === 'input') {
      const ty = (el.type || 'text').toLowerCase();
      return {checkbox: 'checkbox', radio: 'radio', range: 'slider', button: 'button', submit: 'button', search: 'searchbox'}[ty] || 'textbox';
    }
    if (t === 'li' || el.getAttribute('draggable') === 'true') return 'row';
    return t === 'button' ? 'button' : t;
  };
  const layers = () => [...document.querySelectorAll(LAYER)].filter(vis)
    .filter((el) => !el.matches('.mf-tip, [role=tooltip]') && !el.parentElement.closest(LAYER));
  const layerKey = (el) => (el.id ? '#' + el.id : '') + '.' + String(el.className && el.className.baseVal === undefined ? el.className : '').split(/\s+/).slice(0, 3).join('.') + '[' + (el.getAttribute('role') || '') + ']';
  const list = (root) => {
    const out = [], seen = new Map();
    const scope = root || document;
    for (const el of scope.querySelectorAll(SEL)) {
      if (!vis(el)) continue;
      if (el.closest('.xterm') && el.tagName !== 'TEXTAREA') continue;
      const role = roleOf(el), name = nameOf(el), tag = el.tagName.toLowerCase();
      const k = tag + '|' + role + '|' + name;
      const nth = seen.get(k) || 0; seen.set(k, nth + 1);
      const r = el.getBoundingClientRect();
      const lay = el.closest(LAYER);
      out.push({
        tag, role, name, nth,
        id: el.id || '',
        cls: String(el.className && el.className.baseVal === undefined ? el.className : '').trim().replace(/\s+/g, ' ').slice(0, 80),
        disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'),
        layer: lay ? layerKey(lay) : '',
        inUi: !!(lay && lay.closest('.mf-float, .ui-dialog, .mf-sheet, .ui-sheet')),
        bbox: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
        type: el.type || '',
        chrome: !!(el.closest('#topbar, #sidebar, .lb-tabs, .lb-views, #settings-nav') || ['panes-btn', 'about-page-btn'].includes(el.id)
          || (String(el.className).includes('mf-bar-btn') && r.top > innerHeight - 44)),
        current: el.getAttribute('aria-selected') === 'true' || el.getAttribute('aria-current') === 'page'
          || el.getAttribute('aria-current') === 'true' || ((el.getAttribute('role') === 'radio' || el.getAttribute('role') === 'menuitemradio') && el.getAttribute('aria-checked') === 'true')
          || /(^| )(is-on|is-active|active|selected|is-selected|is-current)( |$)/.test(String(el.className)),
        draggable: el.getAttribute('draggable') === 'true',
        expanded: el.getAttribute('aria-expanded'),
        haspopup: el.getAttribute('aria-haspopup'),
        style: (() => { const cs = getComputedStyle(el); return {
          'font-size': cs.fontSize, 'font-weight': cs.fontWeight, 'height': cs.height,
          'border-radius': cs.borderRadius, 'padding': cs.padding, 'color': cs.color,
          'background-color': cs.backgroundColor, 'cursor': cs.cursor}; })(),
      });
    }
    return out;
  };
  const find = (spec) => {
    let i = 0;
    for (const el of document.querySelectorAll(SEL)) {
      if (!vis(el)) continue;
      if (el.closest('.xterm') && el.tagName !== 'TEXTAREA') continue;
      if (el.tagName.toLowerCase() !== spec.tag || roleOf(el) !== spec.role) continue;
      // Names that carry a clock ("for 3 minutes") still match a minute later.
      if (nameOf(el).replace(/\d+/g, '#') !== spec.name.replace(/\d+/g, '#')) continue;
      if (i++ === spec.nth) return el;
    }
    return null;
  };
  // Mutations, minus the noise a view makes by itself (clocks, terminals).
  const sig = (n) => {
    const parts = []; let e = n.nodeType === 1 ? n : n.parentElement;
    for (let d = 0; e && d < 4; d++, e = e.parentElement) {
      parts.push(e.id ? '#' + e.id : e.tagName + '.' + String(e.className && e.className.baseVal === undefined ? e.className : '').split(/\s+/)[0]);
      if (e.id) break;
    }
    return parts.join('<');
  };
  const st = { noise: new Set(), learning: true, first: null, count: 0, t0: 0, kinds: new Set() };
  const mo = new MutationObserver((recs) => {
    const now = performance.now();
    for (const r of recs) {
      const t = r.target.nodeType === 1 ? r.target : r.target.parentElement;
      if (!t || t.closest('.xterm, canvas, .xterm-screen')) continue;
      let s = r.type + ':' + (r.attributeName || '') + ':' + sig(r.target);
      // A node in or out says which node: a menu closing is not a clock ticking.
      if (r.type === 'childList') {
        const n = r.addedNodes[0] || r.removedNodes[0];
        if (n && n.nodeType === 1) s += (r.addedNodes.length ? '+' : '-') + n.tagName + '.' + String(n.className && n.className.baseVal === undefined ? n.className : '').split(/\s+/)[0];
      }
      if (st.learning) { st.noise.add(s); continue; }
      if (st.noise.has(s)) continue;
      st.count++; st.kinds.add(s);
      if (st.first === null) st.first = now - st.t0;
    }
  });
  mo.observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true,
    attributeFilter: undefined });
  const busyNow = () => {
    const out = [];
    for (const el of document.querySelectorAll('[aria-busy=true], button, [role=button]')) {
      if (!vis(el)) continue;
      const t = (el.innerText || '').trim();
      if (el.getAttribute('aria-busy') === 'true' || /^[A-Z][a-z]+ing\b.*…$/.test(t)) out.push(nameOf(el) || t);
    }
    return out;
  };
  const fp = () => {
    const out = [];
    for (const el of document.querySelectorAll(SEL)) if (vis(el)) out.push(el.tagName + roleOf(el) + nameOf(el));
    return out.join('|');
  };
  // What the page says after a press: the notices (ui/Toast) and the live
  // status lines.
  const said = () => [...document.querySelectorAll('.ui-toast, [role=status], [role=alert]')]
    .filter(vis).map((el) => (el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 140)).filter(Boolean);
  window.__qa = {
    list, find, fp, layers: () => layers().map(layerKey), nameOf, said,
    learn: () => { st.learning = true; },
    arm: () => { st.learning = false; st.first = null; st.count = 0; st.kinds = new Set(); st.t0 = performance.now(); },
    seen: () => ({ first: st.first === null ? null : Math.round(st.first), count: st.count, kinds: [...st.kinds].slice(0, 6) }),
    busyNow,
    layerControls: (key) => {
      const el = layers().find((l) => layerKey(l) === key); return el ? list(el) : [];
    },
    layerInfo: (key) => {
      const el = layers().find((l) => layerKey(l) === key); if (!el) return null;
      const r = el.getBoundingClientRect();
      return { inUi: !!el.closest('.mf-float, .ui-dialog, .mf-sheet, .ui-sheet') || el.classList.contains('mf-float'),
        role: el.getAttribute('role') || el.tagName.toLowerCase(), cls: String(el.className || '').slice(0, 80),
        bbox: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
        text: (el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 120) };
    },
    occluder: (spec) => {
      const el = find(spec); if (!el) return 'gone';
      const r = el.getBoundingClientRect();
      const at = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
      if (!at || at === el || el.contains(at) || at.contains(el)) return null;
      return at.tagName.toLowerCase() + '.' + String(at.className && at.className.baseVal === undefined ? at.className : '').split(/\s+/).slice(0, 2).join('.') + ' "' + nameOf(at).slice(0, 30) + '"';
    },
  };
})();
""" % {
    "sel": json.dumps(SEL),
    "layer": json.dumps(LAYER),
}


def _qa(page, js, *arg, handle=False):
    """Evaluate `js` (which reads window.__qa) after putting the helper back
    when a press reloaded the page (it is put in per load, not per document);
    `handle`: return a JS handle (evaluate_handle)."""
    try:
        missing = not page.evaluate("!!window.__qa")
    except Exception:  # noqa: BLE001 — the page is navigating
        page.wait_for_load_state("load", timeout=5000)
        missing = not page.evaluate("!!window.__qa")
    if missing:
        page.evaluate(JS_LIB)
    return (page.evaluate_handle if handle else page.evaluate)(js, *arg)


INIT = r"""
(() => {
  const kv = %(local)s;
  // Every load starts from the same browser state: a press that wrote a
  // preference (an order, a pane count) does not carry into the next one.
  try { localStorage.clear(); } catch (e) {}
  for (const k in kv) { try { localStorage.setItem(k, kv[k]); } catch (e) {} }
  window.__qaOpened = [];
  const real = window.open;
  window.open = function (url) { window.__qaOpened.push(String(url || '')); return null; };
  window.alert = function (m) { (window.__qaNative = window.__qaNative || []).push('alert: ' + m); };
  window.confirm = function (m) { (window.__qaNative = window.__qaNative || []).push('confirm: ' + m); return false; };
  window.prompt = function (m) { (window.__qaNative = window.__qaNative || []).push('prompt: ' + m); return null; };
})();
"""


def put_back(body: Dict[str, Any], snap: Dict[str, Any]) -> Dict[str, Any]:
    """The write that undoes ``body``: each of its keys set to its value in
    ``snap`` (the settings before the crawl), or emptied when it had none."""
    out: Dict[str, Any] = {}
    for k, v in body.items():
        old = snap.get(k) if isinstance(snap, dict) else None
        if isinstance(v, dict) and (old is None or isinstance(old, dict)):
            out[k] = put_back(v, old or {})
        else:
            out[k] = old if old is not None else ("" if isinstance(v, str) else None)
    return out


def norm(name: str, titles: List[str]) -> str:
    """A control's kind: its name with session titles, numbers and times out."""
    n = name
    for t in titles:
        n = n.replace(t, "‹s›")
    n = re.sub(r"\d+([.,:]\d+)*", "#", n)
    return n


#: ``--fake-tickets``: Incoming with tickets, without a tracker. The browser
#: is answered these two reads (the server is never given a source, so it
#: never polls one and nothing leaves the computer).
FAKE_SOURCE = {
    "id": "acme",
    "provider": "linear",
    "label": "Acme tracker",
    "project": "ACME",
    "workflow_state": "Todo",
}


def fake_tickets() -> Dict[str, Any]:
    """A listing as ``GET /api/tickets`` answers it: two buckets, five
    tickets (one already started, one a teammate holds, one not eligible)."""
    rows = [
        ("ACME-101", "Password reset email never arrives", "Todo", {}),
        ("ACME-102", "Export the billing report as CSV", "Todo", {}),
        (
            "ACME-103",
            "Dark mode toggle forgets its setting",
            "In Progress",
            {"has_session": True, "session": "acme-103"},
        ),
        (
            "ACME-104",
            "Search index drops accented names",
            "Todo",
            {"claimed_by": {"name": "Sam", "why": "assigned to Sam"}},
        ),
        (
            "ACME-105",
            "Upgrade the date library",
            "Backlog",
            {"eligible": False, "reasons": ["not in the Todo state"]},
        ),
    ]
    tickets = []
    for i, (tid, name, bucket, extra) in enumerate(rows):
        t = {
            "source": "acme",
            "source_label": "Acme tracker",
            "id": tid,
            "slug": tid.lower(),
            "name": name,
            "url": "https://tracker.invalid/" + tid,
            "created_at": "2026-12-2%dT09:00:00Z" % (i + 1),
            "session": tid.lower(),
            "bucket": bucket,
            "has_session": False,
            "eligible": True,
            "reasons": [],
            "mine": True,
            "merge_ready": False,
        }
        t.update(extra)
        tickets.append(t)
    return {
        "sources": ["acme"],
        "source_labels": {"acme": "Acme tracker"},
        "buckets": ["Todo", "In Progress", "Backlog"],
        "bucket_meta": {},
        "done_buckets": [],
        # Each source's ingest states, a list (core/ticket_start.py).
        "ingest_states": {"acme": ["Todo"]},
        "tickets": tickets,
        "errors": [],
        "stale": False,
        "source_status": {
            "acme": {"connect_error": None, "last_test_ok": True, "last_test_at": None}
        },
    }


def fake_answer(method: str, path: str) -> Optional[Dict[str, Any]]:
    """What ``--fake-tickets`` answers for a request, or None to let it go."""
    if method != "GET":
        return None
    bare = path.split("?")[0]
    if bare == "/api/tickets":
        return fake_tickets()
    if bare == "/api/settings/ticketing/sources":
        return {"sources": [dict(FAKE_SOURCE)]}
    return None


def fake_config(real: Dict[str, Any]) -> Dict[str, Any]:
    """``--fake-tickets``: the server's /api/config with ticketing connected,
    so the app shows Incoming for the stand-in source (the rest as it was)."""
    seen = dict(real)
    seen["caps"] = dict(real.get("caps") or {}, ticketing=True)
    return seen


class Crawl:
    def __init__(self, base: str, args, titles: List[str], out: Dict[str, Any]):
        self.base = base.rstrip("/")
        self.a = args
        self.titles = sorted(titles, key=len, reverse=True)
        self.out = out
        self.done_kinds: set = set()
        self.views_seen: set = set()
        self.shots = 0
        self.clean_view = None
        self.clean_url = ""
        self.clean_fp = ""
        self.soft = 0
        self.hard = 0
        self.restore = None
        self.load_s: List[float] = []
        self.resumed: Dict[str, Dict[str, Any]] = {}

    # ----------------------------------------------------------------- page
    def new_page(self, phone: bool):
        w = self.a.width
        ctx = self.browser.new_context(
            viewport={
                "width": 390 if phone else w,
                "height": 844 if (phone or w < 600) else 900,
            },
            is_mobile=phone or w < 600,
            has_touch=phone or w < 600,
            color_scheme="dark",
            accept_downloads=False,
        )
        try:
            ctx.grant_permissions(
                ["clipboard-read", "clipboard-write"], origin=self.base
            )
        except Exception:  # noqa: BLE001
            pass
        local = {"mf_welcome_tour": "true", "mf_hints": "false"}
        ctx.add_init_script(INIT % {"local": json.dumps(local)})
        self.stopped: List[str] = []

        def route(r):
            url = r.request.url
            if not url.startswith(self.base):
                if url.startswith(("data:", "blob:")):
                    return r.continue_()
                self.stopped.append("off-origin " + url[:100])
                return r.abort()
            path = url[len(self.base) :]
            if getattr(self.a, "fake_tickets", False):
                bare = path.split("?")[0]
                if r.request.method == "GET" and bare == "/api/config":
                    real = r.fetch()
                    return r.fulfill(
                        response=real, body=json.dumps(fake_config(real.json()))
                    )
                fake = fake_answer(r.request.method, path)
                if fake is not None:
                    return r.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(fake),
                    )
            if r.request.method != "GET" and OUTWARD.search(path):
                self.stopped.append(r.request.method + " " + path.split("?")[0])
                return r.abort()
            # Settings → how this server is reached: the server re-execs
            # itself to bind anew (core/restart.py), a restart of the server.
            if (
                r.request.method != "GET"
                and path.startswith("/api/settings")
                and re.search(
                    r'"(serve_mode|bind|host|port|tailscale)"',
                    r.request.post_data or "",
                )
            ):
                self.stopped.append(
                    "POST /api/settings (how the server is reached: it restarts)"
                )
                return r.abort()
            if r.request.method == "GET" and re.search(
                r"/github/device|/api/remote-login", path
            ):
                self.stopped.append("GET " + path.split("?")[0])
                return r.abort()
            return r.continue_()

        ctx.route("**/*", route)
        page = ctx.new_page()
        self.errors: List[str] = []
        self.reqs: List[str] = []
        page.on("pageerror", lambda e: self.errors.append("exception: " + str(e)[:200]))
        page.on(
            "console",
            lambda m: (
                self.errors.append("console: " + m.text[:200])
                if m.type == "error"
                else None
            ),
        )

        def on_resp(resp):
            if resp.url.startswith(self.base) and resp.status >= 400:
                self.errors.append(
                    "HTTP %d %s %s"
                    % (
                        resp.status,
                        resp.request.method,
                        resp.url[len(self.base) :][:90],
                    )
                )

        page.on("response", on_resp)
        self.writes: List[tuple] = []

        self.gets: List[str] = []

        def on_req(rq):
            if not rq.url.startswith(self.base):
                return
            if rq.method == "GET":
                self.gets.append(rq.url[len(self.base) :].split("?")[0])
                return
            path = rq.url[len(self.base) :].split("?")[0]
            self.reqs.append(rq.method + " " + path)
            if re.fullmatch(r"/api/(settings|prefs)", path):
                try:
                    self.writes.append((path, json.loads(rq.post_data or "{}")))
                except Exception:  # noqa: BLE001
                    pass

        page.on("request", on_req)
        page.on(
            "popup", lambda p: (self.stopped.append("popup " + p.url[:100]), p.close())
        )
        return ctx, page

    def fingerprint(self, page) -> str:
        names = _qa(page, "() => window.__qa ? window.__qa.fp() : ''")
        return re.sub(r"\d+", "#", names)

    def ensure(self, page, view, path) -> Optional[str]:
        """The view as a fresh load shows it, then ``path``'s openers pressed.
        A press that left the view as it was (same address, no layer, the same
        controls) needs no new load."""
        key = view["id"]
        soft = (
            self.clean_view == key
            and page.url == self.clean_url
            and not _qa(page, "window.__qa ? window.__qa.layers().length : 1")
            and self.fingerprint(page) == self.clean_fp
        )
        if soft:
            self.soft += 1
        else:
            self.hard += 1
            t = time.time()
            self.open_view(page, view)
            self.load_s.append(time.time() - t)
            self.clean_view, self.clean_url = key, page.url
            self.clean_fp = self.fingerprint(page)
        err = self.replay(page, path)
        _qa(page, "window.__qa.learn()")
        page.wait_for_timeout(self.a.learn_ms)
        return err

    def open_view(self, page, view: Dict[str, Any]):
        target = self.base + view["path"]
        if page.url.split("#")[0] == target.split("#")[0]:
            # Same document: a hash change alone would not load it afresh.
            page.evaluate("(u) => history.replaceState(null, '', u)", target)
            page.reload(wait_until="load")
        else:
            page.goto(target, wait_until="load")
        if not view.get("phone"):
            try:
                page.locator("#boot-loading").wait_for(state="detached", timeout=30_000)
            except Exception:  # noqa: BLE001
                pass
        page.wait_for_timeout(400)
        page.evaluate(JS_LIB)
        # The corner "needs you" card is its own view; put it off elsewhere.
        if view.get("later", True):
            for _ in range(3):
                lat = page.locator(".corner-lat, .ask-modal button:has-text('Later')")
                if lat.count() and lat.first.is_visible():
                    try:
                        lat.first.click(timeout=800)
                    except Exception:  # noqa: BLE001
                        break
                    page.wait_for_timeout(200)
                else:
                    break
        for step in view.get("clicks", []):
            try:
                page.locator(step).first.click(timeout=3000)
                page.wait_for_timeout(500)
            except Exception:  # noqa: BLE001
                pass

    def settle(self, page, cap_ms: int = 2500):
        """Wait until no new mutation for 300 ms (cap)."""
        t0 = time.time()
        last = -1
        quiet_since = time.time()
        while (time.time() - t0) * 1000 < cap_ms:
            page.wait_for_timeout(100)
            try:
                # -1 while a press reloads the page (its helper not back yet).
                n = _qa(page, "window.__qa ? window.__qa.seen().count : -1")
            except Exception:  # noqa: BLE001 — the page is navigating
                n = -1
            if n != last:
                last = n
                quiet_since = time.time()
            elif time.time() - quiet_since > 0.3:
                break

    def replay(self, page, path: List[Dict[str, Any]]) -> Optional[str]:
        for spec in path:
            h = _qa(page, "(s) => window.__qa.find(s)", spec, handle=True)
            el = h.as_element()
            if not el:
                return "opener %r not found" % spec["name"]
            try:
                el.click(timeout=2000)
            except Exception as err:  # noqa: BLE001
                return "opener %r: %s" % (spec["name"], str(err).splitlines()[0][:80])
            page.wait_for_timeout(450)
        return None

    # ----------------------------------------------------------------- press
    def press(self, page, view, path, spec) -> Dict[str, Any]:
        rec: Dict[str, Any] = {
            "view": view["id"],
            "via": [p["name"] for p in path],
            "role": spec["role"],
            "tag": spec["tag"],
            "name": spec["name"],
            "cls": spec["cls"],
            "layer": spec.get("layer", ""),
            "marks": [],
        }
        err = self.ensure(page, view, path)
        if err:
            rec.update(outcome="not-reached", detail=err)
            self.clean_view = None
            return rec
        before_layers = set(_qa(page, "window.__qa.layers()"))
        before_said = set(_qa(page, "window.__qa.said()"))
        before_url = page.url
        h = _qa(page, "(s) => window.__qa.find(s)", spec, handle=True)
        el = h.as_element()
        if not el:
            rec.update(
                outcome="not-reached", detail="not on the page after a fresh load"
            )
            return rec
        was_disabled = spec.get("disabled")
        if was_disabled:
            rec.update(outcome="disabled", detail="disabled on a fresh load")
            return rec
        # A box's tick and a field's text are properties: no mutation shows them.
        prop = lambda: el.evaluate(
            "(e) => [e.checked, e.value, e.getAttribute('aria-checked'), e.getAttribute('aria-pressed'), e.getAttribute('aria-expanded')].join('|')"
        )
        try:
            prop_before = prop()
        except Exception:  # noqa: BLE001
            prop_before = None
        del self.errors[:]
        del self.reqs[:]
        del self.gets[:]
        del self.stopped[:]
        del self.writes[:]
        _qa(page, "window.__qa.arm()")
        t0 = time.time()
        try:
            role, tag = spec["role"], spec["tag"]
            if tag == "select":
                opts = el.evaluate("(s) => [...s.options].map(o => o.value)")
                cur = el.evaluate("(s) => s.value")
                other = next((o for o in opts if o != cur), None)
                if other is not None:
                    el.select_option(other, timeout=1500)
            elif role in ("textbox", "searchbox", "spinbutton") or (
                tag == "input"
                and spec.get("type")
                in (
                    "text",
                    "search",
                    "email",
                    "url",
                    "number",
                    "password",
                    "time",
                    "date",
                    "",
                )
            ):
                el.click(timeout=1500)
                page.keyboard.type(
                    (
                        "1"
                        if spec.get("type") in ("number", "time", "date")
                        or role == "spinbutton"
                        else "q"
                    ),
                    delay=10,
                )
            elif role == "slider":
                el.focus()
                page.keyboard.press("ArrowRight")
            elif role == "separator":
                box = el.bounding_box()
                page.mouse.move(
                    box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                )
                page.mouse.down()
                page.mouse.move(
                    box["x"] + box["width"] / 2 + 40,
                    box["y"] + box["height"] / 2 + 40,
                    steps=4,
                )
                page.mouse.up()
            else:
                el.click(timeout=1500, no_wait_after=True)
        except Exception as e:  # noqa: BLE001
            occ = _qa(page, "(s) => window.__qa.occluder(s)", spec)
            rec.update(
                outcome="blocked",
                detail=("covered by " + occ) if occ else str(e).splitlines()[0][:120],
            )
            return rec
        self.settle(page)
        # A press that reloaded the page dropped the helper (it is put in per
        # load, not per document): put it back before reading the page.
        try:
            page.wait_for_load_state("load", timeout=5000)
        except Exception:  # noqa: BLE001 — read what is there
            pass
        if not page.evaluate("!!window.__qa"):
            page.evaluate(JS_LIB)
        seen = _qa(page, "window.__qa.seen()")
        try:
            prop_changed = prop_before is not None and prop() != prop_before
        except Exception:  # noqa: BLE001
            prop_changed = False
        nav = page.url != before_url
        after_layers = _qa(page, "window.__qa.layers()")
        new_layers = [k for k in after_layers if k not in before_layers]
        gone_layers = [k for k in before_layers if k not in after_layers]
        opened = page.evaluate("window.__qaOpened || []")
        shot_png = None
        if (
            self.a.shots_dir
            and self.shots < self.a.max_shots
            and (
                not (
                    nav
                    or new_layers
                    or seen["count"]
                    or self.reqs
                    or gone_layers
                    or opened
                    or prop_changed
                )
                or self.errors
            )
        ):
            try:
                shot_png = page.screenshot()
            except Exception:  # noqa: BLE001
                pass
        native = page.evaluate("window.__qaNative || []")
        said = [t for t in _qa(page, "window.__qa.said()") if t not in before_said]
        if said:
            rec["said"] = said[:3]
        rec["ms"] = seen["first"]
        rec["requests"] = sorted(set(self.reqs))[:6]
        rec["stopped"] = sorted(set(self.stopped))[:4]
        errs = [
            e for e in self.errors if "net::ERR_FAILED" not in e or not self.stopped
        ]
        # A request this crawl stopped fails on purpose: not the app's fault.
        if self.stopped:
            errs = [
                e
                for e in errs
                if "Failed to fetch" not in e
                and "ERR_FAILED" not in e
                and "TypeError: NetworkError" not in e
            ]
        rec["errors"] = errs[:5]
        if nav:
            rec["outcome"], rec["detail"] = "navigated", page.url[len(self.base) :]
        elif new_layers:
            rec["outcome"], rec["detail"] = "layer", ", ".join(new_layers)[:120]
        elif opened:
            rec["outcome"], rec["detail"] = (
                "window",
                "window.open " + ", ".join(opened)[:100],
            )
        elif gone_layers and not (seen["count"] or self.reqs):
            rec["outcome"], rec["detail"] = (
                "changed",
                "closed " + ", ".join(gone_layers)[:100],
            )
        elif seen["count"] or self.reqs or gone_layers or prop_changed:
            rec["outcome"] = "changed"
            rec["detail"] = "%d change(s)%s" % (
                seen["count"],
                (
                    ("; sent " + ", ".join(sorted(set(self.reqs))[:3]))
                    if self.reqs
                    else ""
                ),
            )
        else:
            gets = sorted({g for g in self.gets if g.startswith("/api/")})
            rec["outcome"], rec["detail"] = (
                "nothing",
                "nothing visible, no write, no address change"
                + (("; read " + ", ".join(gets[:3])) if gets else ""),
            )
        if self.stopped:
            rec["outcome"] = "outward-stopped"
        if native:
            rec["errors"].append("native dialog: " + "; ".join(native)[:120])
        # marks
        if rec["outcome"] == "nothing" and spec.get("current"):
            rec["outcome"], rec["detail"] = (
                "current",
                "already the selected one: nothing to change",
            )
        elif rec["outcome"] == "nothing" or (
            seen["first"] is not None
            and seen["first"] > 200
            and not nav
            and not prop_changed
        ):
            if rec["outcome"] not in ("outward-stopped",):
                rec["marks"].append("a")
        if rec["errors"]:
            rec["marks"].append("b")

        # d: stuck busy
        def busy_state():
            b = _qa(page, "window.__qa.busyNow()")
            h2 = _qa(page, "(s) => window.__qa.find(s)", spec, handle=True)
            el2 = h2.as_element()
            st = bool(
                el2
                and el2.evaluate(
                    "(e) => !!(e.disabled || e.getAttribute('aria-busy') === 'true')"
                )
            )
            return b, st

        if rec["outcome"] in ("changed", "nothing", "outward-stopped"):
            busy, still = busy_state()
            if busy or still:
                page.wait_for_timeout(self.a.busy_ms)
                busy, still = busy_state()
            if busy or still:
                rec["marks"].append("d")
                rec["busy"] = busy[:3] or ["the control stays disabled"]
        # f / e: layers
        rec["layers"] = []
        for k in new_layers:
            info = _qa(page, "(k) => window.__qa.layerInfo(k)", k)
            if not info:
                continue
            kids = _qa(page, "(k) => window.__qa.layerControls(k)", k)
            info["key"] = k
            info["controls"] = len(kids)
            rec["layers"].append(info)
            if info["role"] in ("menu", "listbox") and not info["inUi"]:
                rec["marks"].append("f")
            has_back = any(BACK_NAME.search(c["name"] or "") for c in kids)
            info["has_back"] = has_back
            info["kids"] = kids
        if rec["layers"]:
            page.keyboard.press("Escape")
            page.wait_for_timeout(350)
            left = set(_qa(page, "window.__qa.layers()"))
            if left:
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
            for info in rec["layers"]:
                info["escape_closes"] = info["key"] not in left
                if not info["escape_closes"] and not info["has_back"]:
                    rec["marks"].append("e")
        if spec["tag"] == "select":
            rec["marks"].append("f")
            rec["detail"] = (rec.get("detail") or "") + " (a native <select>)"
        if self.writes and self.restore:
            self.restore(list(self.writes))
            del self.writes[:]
            self.clean_view = None
        rec["marks"] = sorted(set(rec["marks"]))
        rec["took_s"] = round(time.time() - t0, 2)
        if rec["marks"] and shot_png:
            self.shots += 1
            p = Path(self.a.shots_dir) / (
                "%s-%03d.png" % (view["id"].replace("/", "_"), self.shots)
            )
            p.write_bytes(shot_png)
            rec["shot"] = str(p)
        return rec

    # ----------------------------------------------------------------- crawl
    def crawl(self, views: List[Dict[str, Any]], destructive: bool):
        from playwright.sync_api import sync_playwright
        from mfpreview.shots import chrome_binary

        with sync_playwright() as p:
            self.browser = p.chromium.launch(
                executable_path=chrome_binary(), headless=True
            )
            try:
                queue = list(views)
                later: List[tuple] = []
                while queue:
                    view = queue.pop(0)
                    if view["id"] in self.views_seen:
                        continue
                    self.views_seen.add(view["id"])
                    ctx, page = self.new_page(view.get("phone", False))
                    self.clean_view = None
                    try:
                        self.crawl_view(page, view, queue, later, destructive)
                    finally:
                        ctx.close()
                    self.flush()
                if destructive and later:
                    for view, path, spec in later:
                        ctx, page = self.new_page(view.get("phone", False))
                        self.clean_view = None
                        try:
                            rec = self.press(page, view, path, spec)
                            rec["pass"] = "destructive"
                            self.undo(page, rec)
                            self.add(rec)
                            self.log(rec)
                            # It asked first: press its verb too, to see it
                            # does what it says and says that it did.
                            for info in rec.get("layers") or []:
                                verb = confirm_verb(info.get("kids") or [])
                                if not verb:
                                    continue
                                r2 = self.press(
                                    page,
                                    view,
                                    path + [dict(spec, _layer=info["key"])],
                                    verb,
                                )
                                r2["pass"] = "destructive-confirm"
                                self.undo(page, r2)
                                self.add(r2)
                                self.log(r2)
                            for info in rec.get("layers") or []:
                                info.pop("kids", None)
                        finally:
                            ctx.close()
                        self.flush()
                elif later:
                    for view, path, spec in later:
                        self.add(
                            {
                                "view": view["id"],
                                "via": [x["name"] for x in path],
                                "role": spec["role"],
                                "tag": spec["tag"],
                                "name": spec["name"],
                                "cls": spec["cls"],
                                "outcome": "skipped",
                                "detail": "removes or closes something (run with --destructive)",
                                "marks": [],
                            }
                        )
            finally:
                self.browser.close()

    def log(self, rec):
        print(
            "  %-12s %-9s %-40s %s %s %s"
            % (
                rec["view"][:12],
                rec.get("outcome", "")[:9],
                (" › ".join(rec["via"] + [rec["name"]]))[:40],
                "".join(rec["marks"]),
                rec.get("ms"),
                " | ".join(rec.get("said") or [])[:60],
            ),
            file=sys.stderr,
            flush=True,
        )

    def undo(self, page, rec):
        try:
            u = page.locator("button:has-text('Undo')")
            if u.count() and u.first.is_visible():
                u.first.click(timeout=1500)
                page.wait_for_timeout(800)
                rec["undo"] = "pressed Undo"
        except Exception as e:  # noqa: BLE001
            rec["undo"] = "Undo failed: " + str(e).splitlines()[0][:80]

    def crawl_view(self, page, view, queue, later, destructive, path=None, depth=0):
        path = path or []
        if self.ensure(page, view, path):
            self.clean_view = None
            return
        if path:
            # only the newest layer's controls
            key = path[-1].get("_layer")
            ctrls = _qa(page, "(k) => window.__qa.layerControls(k)", key) if key else []
        else:
            ctrls = _qa(page, "() => window.__qa.list()")
        self.out["found"] += len(ctrls)
        for spec in ctrls:
            where = (
                "*"
                if (spec.get("chrome") or (path and path[0].get("chrome")))
                else view["id"]
            )
            if view.get("phone"):
                where = "phone:" + where
            kind = (
                where,
                spec["role"],
                norm(spec["name"], self.titles),
                spec["cls"].split(" ")[0] if spec["cls"] else "",
                spec.get("layer", "")[:30],
            )
            kkey = json.dumps(kind)
            if kkey in self.resumed:
                # Pressed in an earlier run of this crawl: walk into the layers
                # it opened then, for what that run did not reach.
                old = self.resumed.pop(kkey)
                self.done_kinds.add(kind)
                if depth < self.a.depth and not OUTWARD_NAME.search(spec["name"] or ""):
                    for lk in old.get("layer_keys") or []:
                        self.crawl_view(
                            page,
                            view,
                            queue,
                            later,
                            destructive,
                            path + [dict(spec, _layer=lk)],
                            depth + 1,
                        )
                if old.get("outcome") == "navigated":
                    vid = "nav:" + old["detail"].split("?")[0]
                    if (
                        vid not in self.views_seen
                        and len(self.views_seen) + len(queue) < self.a.max_views
                    ):
                        queue.append(
                            {
                                "id": vid,
                                "path": old["detail"],
                                "phone": view.get("phone", False),
                            }
                        )
                continue
            if kind in self.done_kinds:
                continue
            self.done_kinds.add(kind)
            if self.a.skip_chrome and where == "*":
                continue
            if spec["tag"] == "textarea" and "xterm" in spec["cls"]:
                self.add(
                    {
                        "view": view["id"],
                        "via": [x["name"] for x in path],
                        "role": spec["role"],
                        "tag": spec["tag"],
                        "name": spec["name"],
                        "cls": spec["cls"],
                        "outcome": "skipped",
                        "detail": "terminal input: typing reaches the agent",
                        "marks": [],
                    }
                )
                continue
            if spec["tag"] == "a" and spec["role"] == "link":
                href = _qa(
                    page,
                    "(s) => { const e = window.__qa.find(s); return e ? e.href : '' }",
                    spec,
                )
                if href and not href.startswith(self.base):
                    self.add(
                        {
                            "view": view["id"],
                            "via": [x["name"] for x in path],
                            "role": "link",
                            "tag": "a",
                            "name": spec["name"],
                            "cls": spec["cls"],
                            "outcome": "skipped",
                            "detail": "link to another site: " + href[:80],
                            "marks": [],
                        }
                    )
                    continue
            if DESTRUCTIVE.search(spec["name"] or ""):
                later.append((view, path, spec))
                continue
            if (
                getattr(self.a, "destructive_only", False)
                and not is_opener(spec)
                # On the phone page a session opens from its row (its name).
                and not (view.get("phone") and "‹s›" in kind[2])
            ):
                # Only what leads to more controls is pressed in this mode.
                continue
            rec = self.press(page, view, path, spec)
            rec["kind"] = kkey
            rec["layer_keys"] = [i["key"] for i in rec.get("layers") or []]
            self.add(rec)
            self.log(rec)
            if rec.get("outcome") == "navigated":
                to = rec["detail"]
                vid = "nav:" + to.split("?")[0]
                if (
                    vid not in self.views_seen
                    and len(self.views_seen) + len(queue) < self.a.max_views
                ):
                    queue.append(
                        {"id": vid, "path": to, "phone": view.get("phone", False)}
                    )
            outward = (
                bool(OUTWARD_NAME.search(spec["name"] or ""))
                or rec.get("outcome") == "outward-stopped"
            )
            if rec.get("layers") and depth < self.a.depth:
                for info in rec["layers"]:
                    if not info.get("kids"):
                        continue
                    child_path = path + [dict(spec, _layer=info["key"])]
                    if outward:
                        # up to the confirm step: list, press only the way back
                        for kid in info["kids"]:
                            if BACK_NAME.search(kid["name"] or ""):
                                r2 = self.press(page, view, child_path, kid)
                                self.add(r2)
                            else:
                                self.add(
                                    {
                                        "view": view["id"],
                                        "via": [x["name"] for x in child_path],
                                        "role": kid["role"],
                                        "tag": kid["tag"],
                                        "name": kid["name"],
                                        "cls": kid["cls"],
                                        "outcome": "skipped",
                                        "detail": "confirm step of an outward action",
                                        "marks": [],
                                    }
                                )
                        continue
                    self.crawl_view(
                        page, view, queue, later, destructive, child_path, depth + 1
                    )
            for info in rec.get("layers") or []:
                info.pop("kids", None)

    def add(self, rec):
        self.out["presses"].append(rec)
        if len(self.out["presses"]) % 10 == 0:
            self.flush()

    def flush(self):
        if self.a.out:
            Path(self.a.out).write_text(json.dumps(self.out, indent=1))


def default_views(phone_only: bool, settings: bool) -> List[Dict[str, Any]]:
    from mfpreview.shots import SETTINGS_SECTIONS_1_0

    if phone_only:
        return [{"id": "phone", "path": "/m", "phone": True}]
    v = [
        {"id": "terminals", "path": "/"},
        {"id": "routes", "path": "/#routes"},
        {"id": "routes/saved", "path": "/#routes/saved"},
        {"id": "routes/canvas", "path": "/#routes/canvas"},
        {"id": "needs-you", "path": "/#needs-you"},
        {"id": "incoming", "path": "/#intake/tickets"},
        {"id": "projects", "path": "/", "clicks": ["#view-projects-btn"]},
        {"id": "numbers", "path": "/#reports"},
        {"id": "corner-card", "path": "/", "later": False},
    ]
    if settings:
        v += [
            {"id": "settings/" + s, "path": "/#settings/" + s}
            for s in SETTINGS_SECTIONS_1_0
        ]
    # Only asked for by name (--views): the first run, for a not-onboarded home.
    v += [
        {"id": "firstrun/" + step, "path": "/#first-run/" + step, "only_named": True}
        for step in ("agent", "project", "task")
    ]
    return v


def consistency(presses: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Candidates for mark g: one name drawn by several base classes."""
    by_name: Dict[str, set] = {}
    for p in presses:
        n = (p.get("name") or "").strip()
        if not n or p.get("role") not in ("button", "link", "menuitem", "tab"):
            continue
        base = (p.get("cls") or "").split(" ")
        by_name.setdefault(n.lower(), set()).add(" ".join(base[:2]))
    return {n: sorted(c) for n, c in by_name.items() if len(c) > 1}


MARKS = {
    "a": "nothing visible within 200 ms",
    "b": "an error",
    "d": "stuck busy",
    "e": "no way back",
    "f": "menu not from ui/",
}


def summarize(paths: List[str]) -> str:
    """The runs' counts, their marked presses and the candidates for g, as
    Markdown (the tables of docs/qa/1.0-ux-sweep.md)."""
    runs = [json.loads(Path(p).read_text()) for p in paths]
    out = [
        "| Run | Views | Controls listed | Kinds | Pressed | Skipped | a | b | d | e | f |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        pr = r["presses"]
        pressed = [
            p
            for p in pr
            if p.get("outcome") not in ("skipped", "disabled", "not-reached")
        ]
        views = sorted({p["view"] for p in pr})
        m = {k: sum(1 for p in pr if k in p.get("marks", [])) for k in MARKS}
        out.append(
            "| %s %s | %d | %d | %d | %d | %d | %s |"
            % (
                r.get("scenario"),
                (
                    "phone page"
                    if r.get("surface", "").startswith("phone")
                    else "%s px" % r.get("width")
                ),
                len(views),
                r.get("found", 0),
                len(pr),
                len(pressed),
                sum(1 for p in pr if p.get("outcome") == "skipped"),
                " | ".join(str(m[k]) for k in MARKS),
            )
        )
    out.append("")
    out.append("| Run | View | Control (via) | Marks | What happened |")
    out.append("|---|---|---|---|---|")
    for r in runs:
        tag = "%s %s" % (
            r.get("scenario"),
            "phone" if r.get("surface", "").startswith("phone") else r.get("width"),
        )
        for p in r["presses"]:
            marks = [m for m in p.get("marks", []) if m != "a"] + (
                ["a"]
                if "a" in p.get("marks", []) and p.get("outcome") == "nothing"
                else []
            )
            if not marks:
                continue
            what = (p.get("detail") or "")[:90]
            if p.get("errors"):
                what += " — " + "; ".join(p["errors"])[:120]
            out.append(
                "| %s | %s | %s | %s | %s |"
                % (
                    tag,
                    p["view"],
                    " › ".join(
                        p.get("via", []) + [p.get("name") or "(no name)"]
                    ).replace("|", "/")[:110],
                    "".join(sorted(marks)),
                    what.replace("|", "/"),
                )
            )
    out.append("")
    names: Dict[str, set] = {}
    for r in runs:
        for p in r["presses"]:
            if (
                p.get("role") in ("button", "link", "menuitem", "tab")
                and (p.get("name") or "").strip()
            ):
                base = " ".join((p.get("cls") or "").split()[:2]) or "(no class)"
                names.setdefault(p["name"].strip(), set()).add(base)
    out.append("| Name | Drawn as |")
    out.append("|---|---|")
    for n, cls in sorted(names.items()):
        if len(cls) > 1:
            out.append(
                "| %s | %s |" % (n.replace("|", "/")[:60], ", ".join(sorted(cls))[:160])
            )
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--scenario", default="v1-fleet")
    ap.add_argument("--url", help="use a preview already up (skip boot)")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--phone", action="store_true", help="the phone page /m")
    ap.add_argument("--views", help="comma list of view ids to keep (default: all)")
    ap.add_argument("--no-settings", action="store_true")
    ap.add_argument(
        "--skip-chrome",
        action="store_true",
        help="leave out the top bar, lower bar and sidebar (pressed in another run)",
    )
    ap.add_argument("--depth", type=int, default=3)
    ap.add_argument("--max-views", type=int, default=60)
    ap.add_argument(
        "--destructive", action="store_true", help="also press delete/close, last"
    )
    ap.add_argument(
        "--destructive-only",
        action="store_true",
        help="the last pass alone: press only the controls that open more"
        " controls (menus, dialogs, tabs) to reach the destructive ones, then"
        " press those, their confirm step and a toast's Undo",
    )
    ap.add_argument(
        "--fake-tickets",
        action="store_true",
        help="Incoming with five tickets on one source, answered in the browser"
        " (no tracker is configured or reached)",
    )
    ap.add_argument("--learn-ms", type=int, default=300)
    ap.add_argument("--busy-ms", type=int, default=4000)
    ap.add_argument("--max-shots", type=int, default=25)
    ap.add_argument("--shots-dir")
    ap.add_argument(
        "--resume",
        action="store_true",
        help="keep the presses already in --out; press only the rest",
    )
    ap.add_argument("-o", "--out")
    ap.add_argument(
        "--summary",
        nargs="+",
        metavar="JSON",
        help="print the tables for these runs and stop",
    )
    a = ap.parse_args(argv)
    if a.summary:
        sys.stdout.write(summarize(a.summary))
        return 0
    if not a.out:
        ap.error("-o/--out is required")
    if a.shots_dir:
        Path(a.shots_dir).mkdir(parents=True, exist_ok=True)

    from mfpreview.sandbox import Sandbox, call

    sb = None
    run_dir = None
    base = a.url
    if not base:
        import preview  # noqa: F401  registers the scenarios kept outside mfpreview
        from mfpreview import scenarios
        from mfpreview.shots import seen_floor

        parent = tempfile.gettempdir()
        run_dir = Path(tempfile.mkdtemp(prefix="mfqa-run-", dir=parent))
        sc = scenarios.get(a.scenario)
        sb = Sandbox(
            scenario=a.scenario,
            scratch_parent=parent,
            run_dir=run_dir,
            onboarded=sc.get("onboarded", True),
        )
        sb.start(timeout=120)
        base = sb.base_url
    try:
        from mfpreview.shots import seen_floor

        if sb is not None:
            from mfpreview import scenarios

            scenarios.seed(sb, a.scenario)
        # As the preview's shots do: the person is on 1.0 already, so What
        # moved and What's new do not open over every press.
        try:
            version = str(
                call(base, "GET", "/api/remote/hello")[1].get("version") or ""
            )
        except Exception:  # noqa: BLE001
            version = ""
        call(
            base,
            "POST",
            "/api/prefs",
            {
                "welcome_tour": True,
                "hints": False,
                "whats_new_seen": seen_floor(version),
            },
        )
        try:
            rows = call(base, "GET", "/api/instances")[1]
            titles = [r.get("title", "") for r in rows if isinstance(r, dict)]
        except Exception:  # noqa: BLE001
            titles = []
        titles += [t.split("::", 1)[-1] for t in titles if "::" in t]
        views = default_views(a.phone, not a.no_settings)
        if a.views:
            keep = set(a.views.split(","))
            views = [v for v in views if v["id"] in keep]
        else:
            views = [v for v in views if not v.get("only_named")]
        out = {
            "scenario": a.scenario,
            "width": 390 if a.phone else a.width,
            "surface": "phone page /m" if a.phone else "web",
            "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "found": 0,
            "presses": [],
        }
        c = Crawl(base, a, titles, out)
        if a.resume and Path(a.out).exists():
            old = json.loads(Path(a.out).read_text())
            keep = [
                p
                for p in old.get("presses", [])
                if p.get("kind") and p.get("outcome") not in ("not-reached",)
            ]
            out["presses"] = keep
            out["found"] = old.get("found", 0)
            c.resumed = {p["kind"]: p for p in keep}
        # A press that changes a setting (a theme, a switch) is put back after
        # it, so the next press starts from the scenario's own settings.
        try:
            snaps = {
                "/api/settings": call(base, "GET", "/api/settings")[1].get("settings")
                or {},
                "/api/prefs": call(base, "GET", "/api/prefs")[1],
            }
        except Exception:  # noqa: BLE001
            snaps = None

        def restore(writes):
            for path, body in writes:
                if isinstance(body, dict):
                    try:
                        call(base, "POST", path, put_back(body, snaps.get(path) or {}))
                    except Exception:  # noqa: BLE001
                        pass

        if snaps is not None:
            c.restore = restore
        c.crawl(views, a.destructive or a.destructive_only)
        out["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        pr = out["presses"]
        out["summary"] = {
            "views": sorted(c.views_seen),
            "controls_found": out["found"],
            "kinds": len(pr),
            "pressed": sum(
                1
                for p in pr
                if p.get("outcome") not in ("skipped", "disabled", "not-reached")
            ),
            "by_outcome": {
                k: sum(1 for p in pr if p.get("outcome") == k)
                for k in sorted({p.get("outcome") for p in pr})
            },
            "by_mark": {
                m: sum(1 for p in pr if m in p.get("marks", [])) for m in "abdef"
            },
            "loads": {
                "fresh": c.hard,
                "kept": c.soft,
                "mean_s": round(sum(c.load_s) / max(1, len(c.load_s)), 2),
            },
        }
        out["consistency"] = consistency(pr)
        c.flush()
        print(json.dumps(out["summary"], indent=1))
    finally:
        if sb is not None:
            sb.stop()
            shutil.rmtree(run_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
