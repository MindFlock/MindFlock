"""A stand-in for Projects' server, for the ``projects`` preview scenario.

The real server (``routes/project_board.py``) computes every state word from
facts a scratch MindFlock cannot have (merged PRs, deploys, live checks,
days of cards), and Tell is not on it yet. This stand-in keeps the real
routes (their guest and phone checks too) and stands in for the
``core.projects`` functions they call, with invented data in
PROJECTS-API.md's shapes, so the page can be seen in every state and the
browser journeys can drive it; Tell and told are its own routes. Nothing of
it ships: it is copied into the scratch home as an extension.

The scene is ``scene.txt`` beside it: ``thirty`` (the same seven with thirty
sessions in all), ``seven`` (seven projects and one
offer, the default), ``first`` (sessions but no project: six groups to
sort), ``forty`` (forty loose sessions in eight groups), ``empty``
(nothing); a second word ("seven 2") starts a scene afresh. ``POST /api/_preview/projects/prove {id, statement}`` makes a
point true (as a live check would) and sends ``projects.changed``.

All names, projects and numbers are made up.
"""

from __future__ import annotations

import copy
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.addons.base import Addon

HERE = Path(__file__).resolve().parent
SCENE_FILE = HERE / "scene.txt"

H = 3600
D = 86400
WORDS = ("stuck", "you", "no_finish", "other", "track", "done")


def _scene() -> str:
    try:
        return SCENE_FILE.read_text().strip() or "seven"
    except OSError:
        return "seven"


def _fact(text: str, age: int = 0, opens: Optional[dict] = None) -> dict:
    now = time.time()
    return {
        "id": "f-" + uuid.uuid4().hex[:6],
        "kind": "fact",
        "text": text,
        "at": now - age,
        "age_s": age,
        "device": None,
        "open": opens,
    }


def _proof(kind: str, text: str, age: int = D) -> dict:
    return {"kind": kind, "text": text, "at": time.time() - age, "by": "live check", "fact": _fact(text, age)}


def _st(n: int, text: str, state: str = "open", proof=None, missing=None, kinds=None, sessions=None) -> dict:
    return {
        "id": "s-%08x" % (0x1000 + n + hash(text) % 9000),
        "n": n,
        "text": text,
        "state": state,
        "proof": proof or [],
        "missing": missing if missing is not None else ([] if state == "true" else ["merged", "checked_live"]),
        "proof_kinds": kinds or ["merged", "checked_live"],
        "sessions": sessions or [],
        "agreed": True,
    }


def _work(lid: str, title: str, icon: str, line: str, device: Optional[str] = "rig", **kw) -> dict:
    row = {"lineage_id": lid, "title": title, "device": device, "state_icon": icon, "line": line, "joined": "certain"}
    row.update(kw)
    return row


def _seven() -> List[dict]:
    """The design's seven projects (all made up)."""
    return [
        {
            "id": "p-0000000001", "name": "Partner API keys", "word": "stuck", "label": "Stuck", "age": 3 * D,
            "reason": "Nobody’s move: merged 3 days ago, the deploy expected within 30 min never came, and no session is working on it.",
            "who": {"who": None}, "people": [{"name": "Noor", "role": "partner team", "from": "ticket"}], "owed": "slipped, not told",
            "statements": [
                _st(1, "A partner can create an API key from the settings page", "true", [_proof("merged", "Merged · PR #301"), _proof("checked_live", "Checked live · 25 Dec")]),
                _st(2, "Keys can be revoked and stop working within a minute", "true", [_proof("merged", "Merged · PR #305"), _proof("test", "31 tests pass")]),
                _st(3, "Keys are rate limited per partner", "open", [_proof("merged", "Merged · PR #312")], ["deployed", "checked_live"]),
                _st(4, "The partner guide explains keys", "open", [], ["merged"]),
            ],
            "now": "", "next": "Deploy PR #312, then a live check of the rate limit.",
            "in_the_way": "The deploy expected within 30 minutes of the merge never came, 3 days ago. Nobody’s move.",
            "work": [_work("l-pak1", "partner-keys", "landed", "PR #312 merged · not deployed", "laptop"), _work("l-pak2", "partner-guide", "idle", "Waits for the deploy")],
        },
        {
            "id": "p-0000000002", "name": "Nightly search rebuild", "word": "you", "label": "Waiting on you · 2 d", "age": 2 * D,
            "reason": "A failed live check waits for your answer: nothing starts the job on the live server.",
            "who": {"who": "you", "card": "c-2", "asked_at": time.time() - 2 * D}, "people": [{"name": "Jonas", "role": "support lead", "from": "prompt"}],
            "card": {"id": "c-2", "hash": "#needs-you/search-rebuild", "if_no_answer": "it waits"},
            "statements": [
                _st(1, "The search index is rebuilt every night", "true", [_proof("merged", "Merged · PR #220"), _proof("deployed", "Deployed 26 Dec")]),
                _st(2, "A rebuild finishes before 6:00", "false", [], ["checked_live"], ["checked_live"]),
                _st(3, "Support can see when it last ran", "open", [], ["merged"]),
            ],
            "now": "", "next": "Fix the job’s start on the live server; then check it live tomorrow at 6:00.",
            "in_the_way": "The live check failed: nothing starts the job on the live server. Your answer: fix it, or look first.",
            "work": [_work("l-nsr1", "search-rebuild", "asks", "Asks: the live check failed"), _work("l-nsr2", "search-status", "idle", "Waits on point 2", "laptop")],
        },
        {
            "id": "p-0000000003", "name": "Invoice export", "word": "you", "label": "Waiting on you", "age": 2 * H,
            "reason": "One answer, A4 or US Letter, holds the PDF; Sam’s sign-off waits behind it.",
            "who": {"who": "you", "card": "c-3", "asked_at": time.time() - 2 * H},
            "people": [{"name": "Sam", "role": "finance lead", "from": "ticket", "told_words": "23 Dec (6 days ago)", "told_at": time.time() - 6 * D}, {"name": "Priya", "role": "support", "from": "ticket", "told_words": "27 Dec (2 days ago)", "told_at": time.time() - 2 * D}],
            "owed": "owed news",
            "card": {"id": "c-3", "hash": "#needs-you/pdf-layout", "if_no_answer": "it waits"},
            "statements": [
                _st(1, "Finance can download a month of invoices as one CSV", "true", [_proof("merged", "Merged · PR #412 · 48 tests pass"), _proof("deployed", "Deployed 26 Dec"), _proof("checked_live", "Checked live: a 31-day export, 1,870 rows · 26 Dec 17:05")]),
                _st(2, "Amounts in the CSV keep two decimals", "true", [_proof("test", "Its test passes on main"), _proof("checked_live", "Live: 1,870 of 1,870 amounts with 2 decimals")]),
                _st(3, "An export of 10,000+ rows finishes in under a minute", "true", [_proof("merged", "Merged · PR #415"), _proof("deployed", "Deployed 28 Dec"), _proof("checked_live", "Timed live: 38 s for 24,000 rows · 28 Dec 16:40")]),
                _st(4, "Support can resend an invoice email from the admin page", "true", [_proof("you_said", "You said it works · 27 Dec (“tried it, fine”)")], kinds=["you_said"]),
                _st(5, "Each invoice can be downloaded as a PDF", "open", [], ["deployed", "checked_live"], sessions=["l-inv1"]),
                _st(6, "Sam’s team signs off on the PDF", "open", [], ["you_said"], ["you_said"]),
            ],
            "decisions": [{
                "id": "d-1", "at": time.time() - 3 * D, "at_words": "26 Dec", "by": "you", "kind": "question",
                "asked": "Export in the background, or make the person wait?", "said": "In the background, with a note when it is ready",
                "why": "A month of invoices took four minutes in the browser.", "others": ["Make the person wait, with a progress bar"],
                "statement": {"id": "s-3", "n": 3, "text": "An export of 10,000+ rows finishes in under a minute"}, "session": "export-bg-job",
            }],
            "now": "pdf-layout on rig lays out the PDF; 14 of 20 tests pass.",
            "next": "Ship it: tests, PR, deploy, live check. Then Sam’s team signs off.",
            "in_the_way": "A4 or US Letter? The PDF layout can’t finish without it.",
            "work": [
                _work("l-inv1", "pdf-layout", "asks", "Lays out the invoice PDF · Ship it 1/5"),
                _work("l-inv2", "pdf-fonts", "working", "Worker of pdf-layout · joined with its lead"),
                _work("l-inv3", "export-bg-job", "landed", "PR #415 merged · deployed · checked live", "laptop"),
                _work("l-inv4", "mail-template", "idle", "", "laptop", joined="topic", why="Joined because its topic matches “resend invoice email”"),
                _work("l-inv5", "csv-export", "closed", "PR #412 merged", "laptop"),
                _work("l-inv6", "csv-decimals", "closed", "Done", "laptop"),
                _work("l-inv7", "resend-email", "closed", "Done", "laptop"),
            ],
        },
        {
            "id": "p-0000000004", "name": "Sign-in links", "word": "you", "label": "Waiting on you", "age": 12 * 60,
            "reason": "Work to check: sign-in emails from a queue. Then deploy and a live check.",
            "who": {"who": "you", "card": "c-4", "asked_at": time.time() - 12 * 60}, "people": [{"name": "Lea", "role": "product", "from": "prompt"}],
            "card": {"id": "c-4", "hash": "#needs-you/signin-queue", "if_no_answer": "it waits"},
            "statements": [
                _st(1, "A person can sign in with a link sent by email", "true", [_proof("merged", "Merged · PR #88")]),
                _st(2, "A link works once and expires after 15 minutes", "true", [_proof("test", "12 tests pass")]),
                _st(3, "Sign-in emails go out through the queue", "open", [], ["merged", "deployed"], sessions=["l-sil1"]),
                _st(4, "It works on the live site", "open", [], ["checked_live"], ["checked_live"]),
                _st(5, "The old password page redirects", "open", [], ["merged"]),
            ],
            "now": "signin-queue finished; its work waits for your check.",
            "next": "Merge, deploy, then a live check of a real sign-in.",
            "in_the_way": "Work to check: sign-in emails from a queue.",
            "work": [_work("l-sil1", "signin-queue", "review", "Done · waits for your check")],
        },
        {
            "id": "p-0000000005", "name": "Phone push settings", "word": "other", "label": "Waiting on Omar", "age": D,
            "reason": "Omar’s move since yesterday 16:00: review PR #88. Last asked: yesterday 16:00, when the review was requested.",
            "who": {"who": "Omar", "since": time.time() - D, "last_asked_at": time.time() - D, "reminder": "Hi Omar, could you look at PR #88 (phone push settings) today? It is the last thing before it ships."},
            "people": [{"name": "Lea", "role": "product", "from": "ticket"}],
            "statements": [
                _st(1, "A person can turn push off per kind", "true", [_proof("test", "22 tests pass")]),
                _st(2, "The setting syncs to the phone", "true", [_proof("checked_live", "Checked live on a phone · 27 Dec")]),
                _st(3, "Quiet hours hold every push", "true", [_proof("test", "9 tests pass")]),
                _st(4, "It is merged", "open", [], ["merged"], ["merged"]),
            ],
            "now": "", "next": "Omar reviews PR #88; then it merges.",
            "in_the_way": "Omar’s review of PR #88.",
            "work": [_work("l-pps1", "push-settings", "idle", "PR #88 waits for Omar’s review", "laptop")],
        },
        {
            "id": "p-0000000006", "name": "Docs site refresh", "word": "track", "label": "On track", "age": 35 * 60,
            "reason": "The guides are rewritten and checked; next, they go live.",
            "who": {"who": None}, "people": [], "agreed": False,
            "statements": [
                _st(1, "The three setup guides are rewritten", "true", [_proof("merged", "Merged · PR #51")], kinds=["merged"]),
                _st(2, "Every code sample runs as written", "true", [_proof("test", "40 tests pass")], kinds=["test"]),
                _st(3, "No link on the site is broken", "true", [_proof("test", "The link check passes: 412 links")], kinds=["test"]),
                _st(4, "The new guides are live", "open", [], ["deployed"], ["deployed"]),
            ],
            "now": "docs-guides on rig waits for the site to go live.",
            "next": "The site goes live, then a look at it.",
            "in_the_way": "",
            "work": [_work("l-doc1", "docs-guides", "working", "Rewrites the third guide"), _work("l-doc2", "docs-links", "idle", "Waits for the guides", "laptop")],
        },
        {
            "id": "p-0000000007", "name": "Login rate limits", "word": "done", "label": "Done 27 Dec", "age": 2 * D,
            "reason": "All 4 points true; checked live by the live check and by you.",
            "who": {"who": None}, "people": [{"name": "Jonas", "role": "support lead", "from": "ticket"}],
            "statements": [
                _st(i + 1, t, "true", [_proof("checked_live", "Checked live · 27 Dec")])
                for i, t in enumerate(["Five wrong passwords lock for 15 minutes", "A locked person sees why", "Support can unlock", "It holds on the live site"])
            ],
            "now": "", "next": "", "in_the_way": "", "work": [_work("l-lrl1", "rate-limits", "closed", "PR #77 merged · checked live", "laptop")],
        },
    ]


def _offers(n: int, start: int = 0, size: int = 0) -> List[dict]:
    names = ["Webhook retries", "Billing emails", "Search filters", "Onboarding tour", "Audit log", "Dark mode", "CSV import", "Status page"]
    whys = [
        "Same ticket (OPS-41), same branch prefix, 2 computers.",
        "Started from one prompt: 3 sessions and their workers.",
        "Same PR (#140) and its review session.",
        "Same branch prefix (tour/), one team run.",
        "Same ticket (SEC-12).",
        "Same branch prefix (theme/), 2 computers.",
        "One lineage tree: a lead and 4 workers.",
        "Same ticket (OPS-58) and its PR.",
    ]
    goals = ["A failed webhook is tried again, up to 5 times", "Every invoice email has the new footer", "A search can be narrowed by date", "A new person sees the tour once", "Every admin change is in the log", "The app follows the computer's dark mode", "A CSV of 5,000 rows imports in one go", "The status page shows each service"]
    out = []
    for i in range(start, start + n):
        k = i % len(names)
        count = size or 3 + (i % 4)
        out.append({
            "offer_id": "o-%010x" % (i + 1),
            "name": names[k],
            "sessions": [{"lineage_id": "l-o%d-%d" % (i, j), "title": "%s-%d" % (names[k].lower().replace(" ", "-"), j + 1), "device": "laptop" if j % 2 else "rig"} for j in range(count)],
            "why": whys[k],
            "proposed_statement": goals[k],
        })
    return out


# "thirty": the seven projects as a busy owner has them, thirty sessions in
# all (27 in projects, 3 offered as one more). All made up.
_MORE = {
    "p-0000000001": [
        _work("l-pak3", "keys-ratelimit-test", "waiting", "Waits for the deploy of PR #312", "laptop"),
        _work("l-pak4", "partner-guide-draft", "paused", "Paused · a draft of the keys page"),
    ],
    "p-0000000002": [
        _work("l-nsr3", "index-shard-split", "working", "Splits the index in 4 · 9 of 16 tests pass"),
        _work("l-nsr4", "nightly-alerts", "review", "Ready to check · alerts when the rebuild takes over 2 h", "laptop"),
    ],
    "p-0000000004": [
        _work("l-sil2", "magic-link-expiry", "working", "Links expire after 15 minutes · writing tests"),
        _work("l-sil3", "sign-in-email-copy", "review", "Ready to check · the email's new words", "laptop"),
    ],
    "p-0000000005": [
        _work("l-pps2", "push-settings-ui", "waiting", "Waits on Omar's answer: one switch or one per kind", "laptop"),
    ],
    "p-0000000006": [
        _work("l-dsr3", "docs-search-index", "working", "Rebuilds the docs search · 212 of 412 pages"),
        _work("l-dsr4", "docs-dead-links", "landed", "PR #88 merged · 412 links checked"),
    ],
    "p-0000000007": [
        _work("l-lrl2", "rate-limit-dashboard", "landed", "PR #79 merged · deployed", "laptop"),
        _work("l-lrl3", "login-lockout-copy", "landed", "PR #80 merged"),
    ],
}


class _State:
    def __init__(self) -> None:
        self.scene = ""
        self.lock = threading.Lock()
        self.projects: Dict[str, dict] = {}
        self.offers: List[dict] = []
        self.done_earlier = 0

    def load(self) -> None:
        # The file's whole text: writing "seven 2" starts the scene afresh.
        # Routes run in threads: the new scene is built aside and swapped in
        # whole, under a lock, so no call sees it half made (an empty list
        # answered "No such project" right after a scene change).
        raw = _scene()
        if raw == self.scene:
            return
        with self.lock:
            if raw == self.scene:
                return
            scene = raw.split()[0]
            projects: Dict[str, dict] = {}
            offers: List[dict] = []
            done_earlier = 0
            if scene == "seven":
                projects = {p["id"]: p for p in _seven()}
                offers = _offers(1)
                done_earlier = 3
            elif scene == "thirty":
                projects = {p["id"]: p for p in _seven()}
                for pid, rows in _MORE.items():
                    projects[pid]["work"] = projects[pid]["work"] + [dict(r) for r in rows]
                offers = _offers(1)
                done_earlier = 3
            elif scene == "first":
                offers = _offers(6)
            elif scene == "forty":
                # Forty loose sessions: eight groups of five.
                offers = _offers(8, size=5)
            self.projects, self.offers, self.done_earlier = projects, offers, done_earlier
            self.scene = raw


ST = _State()



def _count(p: dict) -> dict:
    sts = p["statements"]
    return {"true": sum(1 for s in sts if s["state"] == "true"), "of": len(sts), "proposed": not p.get("agreed", True)}


def _word(p: dict) -> None:
    """The stand-in's rough rule, after an action: the real server decides."""
    c = _count(p)
    if c["of"] and c["true"] == c["of"] and not c["proposed"]:
        p.update(word="done", label="Done today", reason="All %d points true." % c["of"], who={"who": None}, in_the_way="", next="")
        p.pop("card", None)
    elif c["proposed"]:
        p.update(word="you", label="Waiting on you", reason="The finish line waits for your yes.", who={"who": "you"})
    elif p["word"] == "you" and not p.get("card"):
        p.update(word="track", label="On track", reason="Agreed; %d of %d points true." % (c["true"], c["of"]), who={"who": None})


def _state(p: dict) -> dict:
    return {"word": p["word"], "label": p["label"], "reason": p["reason"], "since": time.time() - p["age"], "age_s": p["age"], "whose_move": p["who"], "fact": _fact(p["reason"], p["age"])}


_GROUP = {"you": "you", "track": "working", "done": "done"}
_NOW = {"you": "waiting", "stuck": "stuck", "track": "moving", "done": "done"}
_STEPS = (("built", "built"), ("checked", "checked"), ("merged", "merged"), ("shipped", "shipped"))


def _ago(s: float) -> str:
    s = max(0, int(s))
    if s < 60:
        return "just now"
    if s < H:
        return "%d min ago" % (s // 60)
    if s < D:
        return "%d h ago" % (s // H)
    return "%d d ago" % (s // D)


def _steps(p: dict) -> List[dict]:
    """built · checked · merged · shipped, from the points' proof (the real
    server reads them from the sessions: core.project_rows.steps)."""
    kinds = {x["kind"] for s in p["statements"] for x in s["proof"]}
    need = {k for s in p["statements"] if s["state"] != "true" for k in (s.get("missing") or [])}
    reached = {
        "built": bool(p["work"]) or bool(kinds),
        "checked": bool(kinds & {"test", "checked_live", "you_said"}),
        "merged": "merged" in kinds and "merged" not in need,
        "shipped": "deployed" in kinds and not need & {"merged", "deployed"},
    }
    out, current = [], False
    for key, label in _STEPS:
        if reached[key]:
            state = "done"
        elif key == "shipped" and p["word"] == "done":
            state = "skip"
        elif not current:
            state, current = "now", True
        else:
            state = "todo"
        out.append({"key": key, "label": label, "state": state})
    return out


def _w200(p: dict) -> dict:
    """The row every surface reads (core.project_rows.row), stood in for."""
    steps = _steps(p)
    card = p.get("card")
    first = p["work"][0]["title"] if p["work"] else ""
    cards = (
        [{"id": card["id"], "hash": card["hash"], "kind": "ask", "text": p["in_the_way"], "title": first, "since": time.time() - p["age"], "age_words": _ago(p["age"])}]
        if card else []
    )
    proofs = [x for s in p["statements"] if s["state"] == "true" for x in s["proof"]]
    latest = proofs[-1]["fact"]["text"] if proofs else ""
    return {
        "kept": True, "sessions": len(p["work"]), "status": p["reason"],
        "now": {"kind": _NOW.get(p["word"], "idle"), "text": p["reason"] if p["word"] == "done" else p["in_the_way"] or p["now"] or p["reason"]},
        "since": {"text": "1 thing finished so far: " + latest if latest else "", "count": 0},
        "steps": steps, "step": next((x["key"] for x in steps if x["state"] == "now"), ""),
        "needs_you": len(cards), "needs_you_hash": cards[0]["hash"] if cards else "", "cards": cards,
        "reports_to": [x["name"] for x in p.get("people", [])],
        "touched_words": _ago(p["age"]), "group": _GROUP.get(p["word"], "idle"),
        "done_at": time.time() - p["age"] if p["word"] == "done" else None,
        "folded": False, "live": True, "hash": "#projects/" + p["id"],
    }


def _row(p: dict) -> dict:
    return {
        **_w200(p),
        "id": p["id"], "name": p["name"], "state": _state(p), "count": _count(p),
        "statements_dots": [s["state"] for s in p["statements"]],
        "who_waits": [x["name"] for x in p.get("people", [])], "owed": p.get("owed"),
        "touched_at": time.time() - p["age"], "touched_age_s": p["age"],
    }


def _list() -> dict:
    from backend.web.core.project_rows import sort_key

    rows = sorted((_row(p) for p in ST.projects.values()), key=sort_key)
    summary = {"you": 0, "working": 0, "idle": 0, "done": 0}
    for r in rows:
        summary[r["group"]] += 1
    return {
        "projects": rows, "summary": summary, "offers": [], "quiet": 0,
        "needs_you": sum(r["needs_you"] for r in rows),
        "done_earlier": ST.done_earlier, "as_of": time.time(), "oldest_fact_age_s": 0,
        "devices_quiet": [], "knows": {"waiting_on_people": True},
    }


def _lede(p: dict) -> dict:
    c = _count(p)
    pid = p["id"]
    word = p["label"].split(" · ")[0]
    # "Waiting on Omar" → "waiting on Omar": only the first letter, never a name.
    first = "%s is %s: %d of %d points of its finish line are %s." % (
        p["name"], word[:1].lower() + word[1:], c["true"], c["of"], "proposed" if c["proposed"] else "true"
    )
    way = p["in_the_way"] or "Nothing is in the way."
    nxt = "Next: " + p["next"] if p["next"] else "Nothing comes next: it is done."
    op = {"hash": "#projects/%s" % pid}
    return {
        "sentences": [{"text": first, "opens": _fact(first, 0, op)}, {"text": way if way.endswith(".") else way + ".", "opens": _fact(way, 0, op)}, {"text": nxt, "opens": _fact(nxt, 0, op)}],
        "written_from": 3 + sum(len(s["proof"]) for s in p["statements"]), "at": time.time(), "oldest_age_s": 2 * H, "by": "template",
        "foot": "Written from %d facts · nothing older than 2 h" % (3 + sum(len(s["proof"]) for s in p["statements"])),
    }


def _page(p: dict) -> dict:
    sts = copy.deepcopy(p["statements"])
    for s in sts:
        s["agreed"] = p.get("agreed", True)
    out = {
        "id": p["id"], "name": p["name"], "state": _state(p), "count": _count(p),
        "touched_at": time.time() - p["age"], "touched_age_s": p["age"], "lede": _lede(p),
        "in_the_way": {"text": p["in_the_way"], "whose_move": p["who"]},
        "now": {"text": p["now"], "sessions": []}, "next": {"text": p["next"]}, "statements": sts,
        "finish_line": {"agreed": p.get("agreed", True), "agreed_words": "on 24 Dec" if p.get("agreed", True) else None,
                        "proposed_by": {"session": (p["work"][0]["title"] if p["work"] else None), "from": ["prompt", "report"]}, "edits": []},
        "people": p.get("people", []), "decisions": p.get("decisions", []), "work": p["work"],
        "unknown": [] if p.get("people") else ["Nobody named as waiting for it"],
        "kept": True, "row": _row(p),
        "left": [s["text"] for s in p["statements"] if s["state"] != "true"],
        "tied_to": {"prs": [], "tickets": []},
        "go": {"lineage_id": p["work"][0]["lineage_id"], "title": p["work"][0]["title"], "why": "open"} if p["work"] else None,
        "history": [],
    }
    if p.get("card"):
        out["in_the_way"]["card"] = p["card"]
    if p["word"] == "stuck":
        # As core.projects._stuck_act: the session the work stopped in.
        late = next((w for w in p["work"] if w["state_icon"] == "landed"), None)
        out["in_the_way"]["act"] = (
            {"label": "Open the merged session", "hash": "#needs-you/" + late["title"]}
            if late else {"label": "Start a new session", "hash": "#new"}
        )
    return out


def _tell(p: dict, person: str) -> dict:
    known = next((x for x in p.get("people", []) if x["name"].lower() == person.lower()), None)
    items = []
    for s in p["statements"]:
        if s["state"] == "true" and s["proof"]:
            items.append({"text": s["text"], "proof": s["proof"][-1]["fact"], "statement": {"id": s["id"], "n": s["n"], "text": s["text"]}, "new": True, "on": bool(known) and s["n"] != 4, "why": ("%s: %s" % (person, "cares") if known and s["n"] != 4 else "not %s’s" % person)})
    items = items[-2:]
    nxt = next((s for s in p["statements"] if s["state"] != "true"), None)
    if nxt:
        items.append({"text": "Next: " + nxt["text"][0].lower() + nxt["text"][1:], "proof": _fact(p["in_the_way"]) if p["in_the_way"] else None, "new": True, "on": bool(known)})
    lines = [i["text"] + "." for i in items if i["on"]]
    draft = ("Hi %s, a short update on %s.\n\n" % (person, p["name"])) + "\n".join(lines) if lines else ""
    return {"person": person, "told_at": (known or {}).get("told_at"), "told_words": (known or {}).get("told_words"), "items": items, "draft": draft}


def _core():
    import sys

    return sys.modules.get("backend.web.core.projects")


def _err(msg: str, status: int, code: str, **extra):
    core = _core()
    e = core.ProjectError(msg, status, code)
    e.extra.update(extra)
    return e


def _get(pid: str) -> dict:
    ST.load()
    p = ST.projects.get(pid)
    if p is None:
        raise _err("No such project.", 404, "no_project")
    return p


def _changed(ids: List[str]) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit("projects.changed", data={"type": "projects", "changed": [i for i in ids if i]})
    except Exception:  # noqa: BLE001 — a preview only
        pass


# ---- what the real routes call (core.projects' functions, stood in for) ----


def board_list() -> dict:
    ST.load()
    return _list()


def project_view(pid: str) -> dict:
    return _page(_get(pid))


def make(*, offer_id: str = "", name: str = "", sessions=None, from_prompt: str = "") -> str:
    ST.load()
    off = next((o for o in ST.offers if o["offer_id"] == offer_id), None)
    if offer_id and off is None:
        raise _err("That offer is gone.", 404, "no_offer")
    name = name or (off or {}).get("name") or "New project"
    pid = "p-%010x" % (len(ST.projects) + 100)
    sts = [_st(1, off["proposed_statement"], "open", [], ["merged"], ["merged"])] if off and off.get("proposed_statement") else []
    ST.projects[pid] = {
        "id": pid, "name": name, "word": "you" if sts else "no_finish", "label": "Waiting on you" if sts else "No finish line yet", "age": 60,
        "reason": "The finish line waits for your yes." if sts else "Nobody has said what done looks like yet.",
        "who": {"who": "you"}, "people": [], "agreed": False, "statements": sts, "now": "", "next": "", "in_the_way": "",
        "work": [_work(x["lineage_id"], x["title"], "idle", "", x["device"]) for x in (off or {}).get("sessions", [])],
    }
    if off:
        ST.offers.remove(off)
    _changed([pid])
    return pid


def not_one(offer_id: str) -> None:
    ST.load()
    ST.offers = [o for o in ST.offers if o["offer_id"] != offer_id]


def move(pid: str, lineage_id: str, to) -> List[str]:
    p = _get(pid)
    row = next((w for w in p["work"] if w["lineage_id"] == lineage_id), None)
    if to == pid:
        if row:
            row.pop("why", None)
            row["joined"] = "certain"
        else:
            o = next((x for off in ST.offers for x in off["sessions"] if x["lineage_id"] == lineage_id), None)
            p["work"].append(_work(lineage_id, (o or {}).get("title") or lineage_id, "idle", "", (o or {}).get("device")))
    elif row:
        p["work"].remove(row)
        if to and to in ST.projects:
            moved = dict(row, joined="certain")
            moved.pop("why", None)
            ST.projects[to]["work"].append(moved)
    _changed([pid, to or ""])
    return [pid] + ([to] if to else [])


def edit_statements(pid: str, payload: dict, *, person: bool, agent_session: str = "") -> None:
    p = _get(pid)
    if payload.get("agree") is True:
        if not person:
            raise _err("Only a person agrees to a finish line.", 403, "person_only")
        p["agreed"] = True
    else:
        keep = {x["id"]: x for x in p["statements"]}
        for sid in payload.get("remove") or []:
            keep.pop(sid, None)
        out = []
        for i, e in enumerate(payload.get("edit") or []):
            kinds = [k for k in (e.get("proof_kinds") or []) if k in ("merged", "deployed", "checked_live", "you_said", "test")]
            if not kinds:
                raise _err("Say how we would know.", 400, "no_proof_kind", id=e.get("id"))
            base = keep.get(e.get("id") or "") or _st(i + 1, e["text"], "open", [], list(kinds), list(kinds))
            out.append(dict(base, text=e["text"], n=i + 1, proof_kinds=kinds))
        p["statements"] = out
    _word(p)
    _changed([pid])


def rename(pid: str, name: str) -> None:
    p = _get(pid)
    p["name"] = name or p["name"]
    _changed([pid])


def set_people(pid: str, people) -> None:
    p = _get(pid)
    p["people"] = [x for x in (people or []) if isinstance(x, dict) and x.get("name")]
    _changed([pid])


def delete(pid: str) -> None:
    _get(pid)
    ST.projects.pop(pid, None)
    _changed([pid])


def tell(pid: str, person: object) -> dict:
    return _tell(_get(pid), str(person or ""))


def told(pid: str, person: object, undo: object = None) -> dict:
    p = _get(pid)
    person = str(person or "")
    ppl = p.setdefault("people", [])
    known = next((x for x in ppl if x["name"] == person), None)
    if isinstance(undo, dict):
        if known is None or known.get("told_at") != undo.get("now"):
            raise _err("They were told again since.", 409, "moved_on")
        known.update(told_at=undo.get("told_at"), told_words=undo.get("told_words"))
        _changed([pid])
        return {"told_at": known["told_at"], "undo": None}
    if known is None:
        known = {"name": person, "from": "you"}
        ppl.append(known)
    prev = {"person": person, "told_at": known.get("told_at"), "told_words": known.get("told_words")}
    known.update(told_at=time.time(), told_words="today")
    p["owed"] = None
    _changed([pid])
    return {"told_at": known["told_at"], "undo": dict(prev, now=known["told_at"])}


def kept_id(pid: str) -> str:
    """Every stand-in project is kept already (core.projects.kept_id turns a
    derived one into a kept one before a person's change)."""
    return _get(pid)["id"]


def now_lines() -> List[dict]:
    from backend.web.core.project_rows import now_line

    return [now_line(r) for r in _list()["projects"]]


def looked(pid: str) -> None:
    _get(pid)


_STOOD_IN = ("board_list", "project_view", "make", "not_one", "move", "edit_statements", "rename", "set_people", "delete", "tell", "told", "kept_id", "now_lines", "looked")


def _stand_in() -> str:
    core = _core()
    if core is None:
        return "no core.projects to stand in for"
    me = globals()
    for name in _STOOD_IN:
        setattr(core, name, me[name])
    return "stood in for %d functions" % len(_STOOD_IN)


# ---- what the real server has no route for: the trial's prove ----


async def _body(req: Request) -> dict:
    try:
        b = await req.json()
    except Exception:  # noqa: BLE001
        return {}
    return b if isinstance(b, dict) else {}


def _gone() -> JSONResponse:
    return JSONResponse({"error": "No such project.", "code": "no_project"}, status_code=404)


class _ProjectsFake(Addon):
    id = "projects-fake"
    label = "Projects (preview stand-in)"

    @property
    def router(self) -> APIRouter:
        r = APIRouter()

        @r.post("/api/_preview/projects/prove")
        async def prove(req: Request):
            b = await _body(req)
            ST.load()
            p = ST.projects.get(str(b.get("id") or ""))
            if not p:
                return _gone()
            want = str(b.get("statement") or "")
            st = next((x for x in p["statements"] if x["id"] == want or (not want and x["state"] != "true")), None)
            if st:
                st.update(state="true", missing=[], proof=st["proof"] + [_proof("checked_live", "Checked live · just now", 0)])
                p["age"] = 0
                _word(p)
            _changed([p["id"]])
            return _page(p)

        return r

    async def on_startup(self, ctx) -> None:
        note = _stand_in()
        try:
            (HERE / "startup.txt").write_text(note)
        except OSError:
            pass


def build(ctx):
    _stand_in()
    return _ProjectsFake(ctx)
