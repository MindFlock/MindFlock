"""One project's row: the words every page says about a project (w200).

"How is X doing?" in one line, built from its sessions' states with no
model call: the Projects list (desktop and phone), a project's own page
and Home's project lines all read it from here, so they say the same
thing at the same moment.

``row(...)`` →::

    {id, name, sessions, status, steps: [{key, label, state}], step,
     needs_you, needs_you_hash, cards: [...], reports_to: [names],
     touched_at, touched_words, group, done_at, folded, kept, hash}

``status`` is ONE sentence (docs/web-api.md "Projects"):

It says what moves and how far it is; what needs the person is never in
it: every page puts "needs you: N" next to the project's name instead.

=========================================  ==================================
What the sessions say                      The sentence
=========================================  ==================================
all work merged (shipped where it runs)    "Done: merged 2 h ago" /
                                           "Done: shipped 2 h ago"
sessions at work                           "2 working · " + the clause
the live check failed                      "… the live check failed"
some merged, not all                       "… 1 of 3 pieces merged"
merged, runs somewhere, not deployed       "Merged, not shipped yet"
checked, not merged                        "Built and checked, ready to
                                           merge"
built, not checked                         "Built, not checked yet"
nothing built                              "Nothing built yet"
no session open                            "No session open · …"
it has tickets (from a ticket or an epic)  "… 3 of 7 tickets done"; every
                                           ticket done: "Done: all 7
                                           tickets done"
=========================================  ==================================

While a session works, an unmerged project's clause is "nothing merged
yet" (or "nothing built yet" with no work at all): the rest is told when
the sessions stop. One session at work says just "Working". ``group``
orders the list: ``you`` (something waits on the person), ``working``,
``idle``, ``done``; a done project folds after :data:`FOLD_DONE_S` ("Done
earlier"), an idle one with no change for :data:`FOLD_QUIET_S` ("Quiet").
"""

from __future__ import annotations

from typing import Dict, List, Optional

from backend.web.core import projects_words as W

#: The four steps to done, in order, with the words the pages show.
STEPS = (
    ("built", "built"),
    ("checked", "checked"),
    ("merged", "merged"),
    ("shipped", "shipped"),
)
#: The current step says it in the -ing form ("merging"), so done (ticked),
#: now and not yet read apart without a legend.
DOING = {
    "built": "building",
    "checked": "checking",
    "merged": "merging",
    "shipped": "shipping",
}
#: A done project folds under "Done earlier" a day after it was done.
FOLD_DONE_S = 86400
#: An idle project with no change for a week folds under "Quiet".
FOLD_QUIET_S = 7 * 86400
#: The list's order.
GROUP_ORDER = {"you": 0, "working": 1, "idle": 2, "done": 3}


def _built(s: dict) -> bool:
    return bool(s.get("unshipped") or s.get("pr") or s.get("merged_at"))


def _checked(s: dict) -> bool:
    check = s.get("check") or {}
    return bool(s.get("verified")) or check.get("state") == "passed"


def _plural(n: int, one: str, many: str) -> str:
    return "%d %s" % (n, one if n == 1 else many)


def progress(facts: List[dict], now: float, tickets: Optional[dict] = None) -> dict:
    """What the sessions say about the way to done: ``{working, waiting,
    built, merged, checked, shipped, runs, failed, done, done_at,
    merged_at, deployed_at, tickets}`` (counts and flags; no words).
    ``tickets``: ``{"done", "of"}`` for a project with tickets (made from a
    ticket or an epic): it is done when every ticket is, and nothing waits,
    works or failed."""
    working = sum(1 for s in facts if s.get("working"))
    waiting = sum(1 for s in facts if s.get("card"))
    built = [s for s in facts if _built(s)]
    merged = [s for s in built if s.get("merged_at")]
    runs = any(s.get("live") is True for s in facts)
    deployed_at = max((float(s.get("deployed_at") or 0.0) for s in facts), default=0.0)
    merged_at = max((float(s.get("merged_at") or 0.0) for s in facts), default=0.0)
    failed = any((s.get("check") or {}).get("state") == "failed" for s in facts)
    all_merged = bool(built) and len(merged) == len(built)
    shipped = all_merged and bool(deployed_at)
    checked = bool(merged) or any(_checked(s) for s in built)
    done = (
        all_merged
        and not working
        and not waiting
        and not failed
        and (shipped or not runs)
    )
    t = tickets if tickets and int(tickets.get("of") or 0) > 0 else None
    if t is not None:
        t = {"done": min(int(t.get("done") or 0), int(t["of"])), "of": int(t["of"])}
        done = t["done"] >= t["of"] and not working and not waiting and not failed
    return {
        "working": working,
        "waiting": waiting,
        "built": len(built),
        "merged": len(merged),
        "all_merged": all_merged,
        "checked": checked,
        "shipped": shipped,
        "runs": runs,
        "failed": failed,
        "done": done,
        "done_at": max(merged_at, deployed_at) if done else 0.0,
        "merged_at": merged_at,
        "deployed_at": deployed_at,
        "prs": sum(1 for s in built if s.get("pr") and not s.get("merged_at")),
        "tickets": t,
    }


def steps(g: dict) -> List[dict]:
    """built · checked · merged · shipped, each ``done``, ``now`` (the
    first one not reached), ``todo`` or ``skip`` (shipped, for done work
    nothing says runs anywhere)."""
    t = g.get("tickets")
    reached = {
        "built": g["built"] > 0,
        "checked": g["checked"],
        # A project with tickets is merged when every ticket is done.
        "merged": t["done"] >= t["of"] if t else g["all_merged"],
        "shipped": g["shipped"] and (not t or t["done"] >= t["of"]),
    }
    out = []
    current = False
    for key, label in STEPS:
        if reached[key]:
            state = "done"
        elif key == "shipped" and g["done"]:
            state = "skip"
        elif not current:
            state, current = "now", True
        else:
            state = "todo"
        step = {"key": key, "label": DOING[key] if state == "now" else label}
        step["state"] = state
        if key == "merged" and t:
            # A project with tickets counts them on its merged step.
            step["note"] = "%d of %d tickets" % (t["done"], t["of"])
        out.append(step)
    return out


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def status(g: dict, sessions: int, now: float, finish: Optional[dict] = None) -> str:
    """The one status sentence (the table in this module's docstring).
    ``finish``: a kept project's finish line as the board counts it
    (``{"done": bool, "since": float}``); it decides Done when it has one."""
    if finish is not None and finish.get("done"):
        at = float(finish.get("since") or 0.0) or g["done_at"]
        age = W.age_words(at, now)
        return "Done: finish line met" + (" " + age if age else "")
    t = g.get("tickets")
    if g["done"] and finish is None and t:
        age = W.age_words(g["done_at"], now)
        return "Done: %s%s" % (
            "its ticket is done" if t["of"] == 1 else "all %d tickets done" % t["of"],
            " " + age if age else "",
        )
    if g["done"] and finish is None:
        word = "shipped" if g["shipped"] else "merged"
        age = W.age_words(g["done_at"], now)
        return "Done: %s%s" % (word, " " + age if age else "")
    # What needs the person is not said here: "needs you: N" stands next to
    # the name on every page. This says what moves and how far it is.
    parts = []
    one = sessions == 1
    if g["working"]:
        parts.append("working" if one else "%d working" % g["working"])
    busy = bool(parts)
    if g["failed"]:
        clause = "the live check failed"
    elif g["merged"] and not g["all_merged"]:
        clause = "%d of %d pieces merged" % (g["merged"], g["built"])
    elif g["all_merged"] and g["runs"] and not g["shipped"]:
        clause = "merged, not shipped yet"
    elif g["all_merged"]:
        clause = "merged"
    elif busy:
        clause = "nothing merged yet" if g["built"] else "nothing built yet"
    elif g["checked"]:
        clause = "built and checked, ready to merge"
    elif g["built"] or g["prs"]:
        clause = "built, not checked yet"
    else:
        clause = "nothing built yet"
    if t and not g["failed"]:
        # "3 of 7 tickets done" says more than the sessions' merges do.
        clause = "%d of %d tickets done" % (t["done"], t["of"])
    if not sessions and not busy:
        parts.append("no session open")
    if not (one and busy and clause in ("nothing merged yet", "nothing built yet")):
        # One session at work says just that: "Working".
        parts.append(clause)
    return _cap(" · ".join(parts))


def group(g: dict, needs_you: int, done: bool) -> str:
    if needs_you or g["waiting"]:
        return "you"
    if g["working"]:
        return "working"
    return "done" if done else "idle"


def left(g: dict, statements: List[dict]) -> List[str]:
    """What is left before it is done, in plain words: the finish line's
    open points when it has one, then the steps not reached."""
    out = ["%s" % s.get("text") for s in statements if s.get("state") != "true"]
    if g["done"]:
        return out
    if g["waiting"]:
        out.append(
            "Answer %s" % ("its question" if g["waiting"] == 1 else "its questions")
        )
    if not g["built"]:
        out.append("Build it: no session has changed anything yet")
    elif not g["checked"]:
        out.append("Check it")
    if g["built"] and not g["all_merged"]:
        out.append("Merge it")
    if g["all_merged"] and g["runs"] and not g["shipped"]:
        out.append("Ship it: it is merged, not deployed yet")
    if g["failed"]:
        out.append("Fix what the live check found")
    t = g.get("tickets")
    if t and t["done"] < t["of"]:
        n = t["of"] - t["done"]
        out.append(
            "Finish its tickets: %d left" % n if n > 1 else "Finish its last ticket"
        )
    return out


def row(
    pid: str,
    name: str,
    facts: List[dict],
    cards: List[dict],
    people: List[dict],
    touched_at: float,
    now: float,
    *,
    kept: bool,
    finish: Optional[dict] = None,
    delivered: Optional[List[dict]] = None,
    looked_at: float = 0.0,
    tickets: Optional[dict] = None,
) -> dict:
    """The row every page shows for one project. ``cards``: its Needs you
    cards, oldest first (``{id, hash, kind, text, since, title}``);
    ``delivered``: what finished beyond the sessions' own facts (the
    deliverables store); ``looked_at``: when the person last opened it;
    ``tickets``: ``{"done", "of"}`` when it has tickets."""
    g = progress(facts, now, tickets)
    done = bool(finish.get("done")) if finish is not None else g["done"]
    done_at = (
        (float(finish.get("since") or 0.0) or g["done_at"])
        if finish is not None and done
        else g["done_at"]
    )
    needs = len(cards)
    grp = group(g, needs, done)
    said = status(g, len(facts), now, finish)
    folded = (grp == "done" and bool(done_at) and now - done_at > FOLD_DONE_S) or (
        grp == "idle" and now - float(touched_at or 0.0) > FOLD_QUIET_S
    )
    return {
        "id": pid,
        "name": name,
        "hash": "#projects/%s" % pid,
        "kept": kept,
        "sessions": len(facts),
        "status": said,
        # The two lines on arrival (THE MEASURE): what it is doing now, and
        # what finished since the person last opened it.
        "now": now_of(facts, cards, g, said),
        "since": since_of(
            deliverables_of(facts) + list(delivered or []), looked_at, now
        ),
        "steps": steps(g) if not (finish is not None and done) else _all_done(),
        "step": next(
            (s["key"] for s in steps(g) if s["state"] == "now"),
            "done" if done else "",
        ),
        "needs_you": needs,
        "needs_you_hash": cards[0]["hash"] if cards else "",
        "cards": [
            {
                "id": c.get("id") or "",
                "hash": c.get("hash") or "",
                "kind": c.get("kind") or "",
                "text": c.get("text") or "",
                "title": c.get("title") or "",
                "since": float(c.get("since") or 0.0),
                "age_words": W.age_words(float(c.get("since") or 0.0), now),
            }
            for c in cards
        ],
        "reports_to": [str(x.get("name") or "") for x in people if x.get("name")],
        "touched_at": touched_at,
        "touched_words": W.age_words(touched_at, now),
        "group": grp,
        "done_at": done_at,
        # Folded: under "Done earlier" (done a day ago) or "Quiet" (idle,
        # no change in a week); the page opens them on a press.
        "folded": folded,
        "tickets": g["tickets"],
        "live": len(facts) > 0 and not folded,
    }


def _all_done() -> List[dict]:
    return [{"key": k, "label": label, "state": "done"} for k, label in STEPS]


def sort_key(r: dict) -> tuple:
    """Waiting on the person first (most waiting first), then working, then
    idle, then done; inside each, the newest change first."""
    return (
        GROUP_ORDER.get(r["group"], 9),
        -int(r.get("needs_you") or 0),
        -float(r.get("touched_at") or 0.0),
        r["name"].lower(),
    )


def now_line(r: dict) -> dict:
    """Home's line for a project (``GET /api/projects/now``): the same
    name, status sentence and needs-you count as the Projects page."""
    return {
        "id": r["id"],
        "name": r["name"],
        "status": r["status"],
        "needs_you": r["needs_you"],
        "needs_you_hash": r["needs_you_hash"],
        "hash": r["hash"],
        "group": r["group"],
        "now": r["now"],
        "since": {"text": r["since"]["text"], "count": r["since"]["count"]},
    }


def cards_by_session(
    cards: List[dict], by_title: Dict[str, str]
) -> Dict[str, List[dict]]:
    """The Needs you cards by the lineage id of the session they are about,
    oldest first (a card with no session is in no project)."""
    out: Dict[str, List[dict]] = {}
    for c in cards:
        sess = c.get("session") if isinstance(c.get("session"), dict) else {}
        title = str(sess.get("title") or "")
        lid = str(sess.get("lineage_id") or "") or by_title.get(title, "")
        if not lid:
            continue
        out.setdefault(lid, []).append(
            {
                "id": str(c.get("id") or ""),
                "hash": "#needs-you/%s" % title if title else "#needs-you",
                "kind": str(c.get("kind") or ""),
                "text": W.clean(c.get("headline") or c.get("subject"), 4000),
                "title": W.clean(sess.get("display_title") or title, 120),
                "since": float(c.get("since") or 0.0),
            }
        )
    for v in out.values():
        v.sort(key=lambda x: x["since"] or 0.0)
    return out


# --------------------------------------------------------------------------- #
# The two lines on arrival: now, and since you last looked (THE MEASURE)
# --------------------------------------------------------------------------- #
#: How many finished things "Since you last looked" lists at most.
SINCE_MAX = 8


def _who(s: dict) -> str:
    return str(s.get("title") or "a session")


#: Card kinds that are finished work to look over, and kinds that are
#: something that failed (the server's card kinds, core.decisions); any
#: other card is a question.
_LOOK_KINDS = ("review", "ready_to_check", "ready_for_pr")
_FAILED_KINDS = (
    "failed_stop",
    "halted",
    "checks",
    "checks_failed",
    "verify",
    "scheduled_failure",
    "unattended",
    "agent_closed",
    "agent_stopped",
    "pr_checks",
)


def _lower_first(text: str) -> str:
    """ "Drafted the notes" → "drafted the notes"; "PR checks" stays."""
    if len(text) > 1 and text[0].isupper() and text[1].islower():
        return text[0].lower() + text[1:]
    return text


def move_of(card: dict) -> str:
    """The person's move for one card, said by its kind: finished work
    ("release-notes finished: drafted the notes. Look it over"), a failure
    ("flaky-ci: Run the tests failed") or a question ("billing-export
    asks: Wants to run a command: uv add redis")."""
    what = str(card.get("text") or "").strip()
    who = str(card.get("title") or "") or "A session"
    kind = str(card.get("kind") or "")
    if kind in _LOOK_KINDS:
        what = _lower_first(what.rstrip(". "))
        return "%s finished%s. Look it over" % (who, ": " + what if what else "")
    if kind in _FAILED_KINDS:
        return "%s: %s" % (who, what or "something failed")
    return "%s asks: %s" % (who, what or "a question for you")


def moving_of(facts: List[dict]) -> str:
    """What moves and on what: "docs-search is working: Build the search
    index (and 1 other)"; "" when nothing works."""
    working = [s for s in facts if s.get("working")]
    if not working:
        return ""
    s = max(working, key=lambda x: float(x.get("touched_at") or 0.0))
    r = s.get("route") or {}
    if r.get("total"):
        step = (": " + r["step"]) if r.get("step") else ""
        what = " is on step %d of %d%s" % (r.get("n") or 0, r["total"], step)
    else:
        task = W.gist(str(s.get("task") or ""), 4000)
        # The task is the words it was given ("Add the CSV export").
        what = (" is working: " + task) if task else " is working"
    more = len(working) - 1
    tail = (" (and %s)" % _plural(more, "other", "others")) if more else ""
    return "%s%s%s" % (_who(s), what, tail)


def now_of(facts: List[dict], cards: List[dict], g: dict, status_text: str) -> dict:
    """What it is doing now, in one line, and whether that is ``moving``,
    ``stuck`` or ``waiting`` (on the person); ``idle`` or ``done`` when
    nothing runs. ``{"text", "kind", "moving"}``: with cards the text is the
    person's move ("3 things need you; first: …") and ``moving`` what moves
    meanwhile ("" when nothing does); whole words, never cut."""
    moving = moving_of(facts)
    if cards:
        first = move_of(cards[0])
        if len(cards) > 1:
            first = "%d things need you; first: %s" % (len(cards), first)
        return {"kind": "waiting", "text": first, "moving": moving}
    halted = next(
        (
            s
            for s in facts
            if (s.get("route") or {}).get("kind") in ("halted", "paused")
        ),
        None,
    )
    if g["failed"]:
        s = next(s for s in facts if (s.get("check") or {}).get("state") == "failed")
        return {
            "kind": "stuck",
            "text": "The live check failed on %s" % _who(s),
            "moving": moving,
        }
    if halted is not None:
        r = halted["route"]
        step = (": " + r["step"]) if r.get("step") else ""
        return {
            "kind": "stuck",
            "text": "%s stopped at step %d of %d%s"
            % (_who(halted), r.get("n") or 0, r.get("total") or 0, step),
            "moving": moving,
        }
    if moving:
        return {"kind": "moving", "text": moving, "moving": ""}
    if g["done"]:
        return {"kind": "done", "text": status_text, "moving": ""}
    if g["built"] and not g["all_merged"]:
        return {"kind": "waiting", "text": status_text, "moving": ""}
    return {"kind": "idle", "text": status_text, "moving": ""}


def deliverables_of(facts: List[dict]) -> List[dict]:
    """What finished, from the sessions' own facts: merged, shipped,
    checked, reported done. ``[{text, session, lineage_id, at, link}]``."""
    out: List[dict] = []
    for s in facts:
        who = _who(s)
        link = str((s.get("pr") or {}).get("url") or "")
        lid = str(s.get("lineage_id") or "")

        def add(at: float, words: str, link: str = link) -> None:
            if at and at > 0:
                out.append(
                    {
                        "text": "%s %s" % (who, words),
                        "session": who,
                        "lineage_id": lid,
                        "at": float(at),
                        "link": link,
                    }
                )

        add(float(s.get("deployed_at") or 0.0), "shipped")
        add(float(s.get("merged_at") or 0.0), "merged")
        check = s.get("check") or {}
        if check.get("state") == "passed":
            add(float(check.get("at") or 0.0), "checked live")
        add(float(s.get("verified_at") or 0.0), "built and checked")
        rep = s.get("report") or {}
        if str(rep.get("status") or "") == "done":
            add(float(rep.get("at") or 0.0), "finished and reported")
    return out


def since_of(items: List[dict], looked_at: float, now: float) -> dict:
    """What changed since the person last opened the project: ``{since_at,
    since_words, text, items: [{text, session, at, age_words, link}]}``,
    newest first. Never opened: the latest few, said so."""
    items = sorted(items, key=lambda x: -float(x.get("at") or 0.0))
    seen = set()
    uniq = []
    for x in items:
        key = (x.get("text"), int(float(x.get("at") or 0.0)))
        if key not in seen:
            seen.add(key)
            uniq.append(x)
    new = [x for x in uniq if float(x["at"]) > looked_at] if looked_at else uniq
    shown = [
        dict(x, age_words=W.age_words(float(x["at"]), now)) for x in new[:SINCE_MAX]
    ]
    # A count and the two newest; no time (the header says the last change).
    newest = ", ".join(x["text"] for x in shown[:2])
    if looked_at and not new:
        text = "Nothing new since you last looked"
    elif not shown:
        text = "Nothing finished yet"
    elif not looked_at:
        text = "%s so far: %s" % (
            _plural(len(new), "thing finished", "things finished"),
            newest,
        )
    elif len(new) == 1:
        text = "Since you last looked, %s" % newest
    else:
        text = "Since you last looked, %d things finished: %s" % (len(new), newest)
    return {
        "since_at": looked_at,
        "since_words": W.age_words(looked_at, now) if looked_at else "",
        "text": text,
        "count": len(new) if looked_at else 0,
        "items": shown,
    }


def go_to(facts: List[dict], cards: List[dict]) -> Optional[dict]:
    """The one "Go to it" button: the session that is the project's current
    work (the one asking, else the newest at work, else the one last
    touched) → ``{lineage_id, title}``; None with no session open."""
    if not facts:
        return None
    by_title = {str(s.get("title") or ""): s for s in facts}
    pick = None
    if cards:
        pick = by_title.get(str(cards[0].get("title") or ""))
    if pick is None:
        working = [s for s in facts if s.get("working")]
        pool = working or facts
        pick = max(pool, key=lambda s: float(s.get("touched_at") or 0.0))
    return {"lineage_id": pick.get("lineage_id") or "", "title": _who(pick)}


def history(facts: List[dict], now: float) -> List[dict]:
    """Everything that finished, newest first (the page folds it)."""
    items = sorted(deliverables_of(facts), key=lambda x: -x["at"])[:50]
    return [dict(x, age_words=W.age_words(x["at"], now)) for x in items]
