"""Projects: the words (PROJECTS-DESIGN.md §3, §8).

Template sentences over what ``core.projects_facts`` decided. Facts decide;
these functions only word them, and every number, name and date in a
sentence comes from the facts handed in. A model may propose a sharper
finish line (:func:`model_statements`) through the same path and limits as
``core.session_purpose``; whatever it returns is checked against its source
and dropped for the template when it says anything the source does not.

Text from prompts, tickets, reports and other computers is data: it is
cleaned (:func:`clean`: control characters out, whitespace folded, length
capped) and always handed out as plain text, never as markup.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from backend.web.core import projects_facts as F

#: What each proof kind is called in a sentence.
KIND_WORDS = {
    "merged": "merged",
    "deployed": "deployed",
    "checked_live": "checked live",
    "you_said": "you say it works",
    "test": "tests with evidence",
}
#: Longest statement text kept, and a project's name.
STATEMENT_CHARS = 200
NAME_CHARS = 80
#: Most statements proposed from one prompt or report.
MAX_PROPOSED = 6
_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
_CTRL_RX = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]"
)
_WS_RX = re.compile(r"\s+")
_SENTENCE_RX = re.compile(r"(?<=[.!?])\s+|\n+")
_NUM_RX = re.compile(r"\d[\d,.:]*")


# --------------------------------------------------------------------------- #
# Plain text
# --------------------------------------------------------------------------- #
def clean(text: object, limit: int = 500) -> str:
    """Text from outside, safe to show as text: control and direction
    characters removed, whitespace folded, cut at ``limit`` on a word."""
    s = _WS_RX.sub(" ", _CTRL_RX.sub("", str(text or ""))).strip()
    if len(s) > limit:
        cut = s[: limit - 1].rsplit(" ", 1)[0] or s[: limit - 1]
        s = cut.rstrip(",;:") + "…"
    return s


def age(seconds: float) -> str:
    """``"2 d"``, ``"3 h"``, ``"12 min"``, ``"a moment"``."""
    s = max(0, int(seconds))
    if s >= 86400:
        return "%d d" % (s // 86400)
    if s >= 3600:
        return "%d h" % (s // 3600)
    if s >= 60:
        return "%d min" % (s // 60)
    return "a moment"


def day(at: float) -> str:
    """``"27 Dec"`` in this computer's time."""
    t = time.localtime(at)
    return "%d %s" % (t.tm_mday, _MONTHS[t.tm_mon - 1])


def and_list(items: List[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return "%s and %s" % (", ".join(items[:-1]), items[-1])


def proof_needed(missing: List[str]) -> str:
    """``"Proof needed: deployed and checked live"`` ("" when nothing is)."""
    words = [KIND_WORDS.get(k, k) for k in missing]
    return "Proof needed: %s" % and_list(words) if words else ""


def points(count: dict) -> str:
    """``"4 of 6 true"`` or, while no person agreed, ``"4 of 6 proposed
    points"`` (never "true" for a proposed finish line)."""
    if count.get("proposed"):
        return "%d of %d proposed points" % (count["true"], count["of"])
    return "%d of %d true" % (count["true"], count["of"])


# --------------------------------------------------------------------------- #
# The state word
# --------------------------------------------------------------------------- #
def _late_words(state: dict, now: float) -> str:
    sess = state.get("late") or {}
    merged = float(sess.get("merged_at") or 0.0)
    if merged:
        return (
            "merged %s ago, the deploy expected by now never came, and no "
            "session is working on it" % age(now - merged)
        )
    return "the deploy expected by now never came, and no session is working on it"


def card_words(card: Optional[dict]) -> str:
    """A card in a sentence: a question is quoted after what it is ("A
    question: “Which database?”"), a statement stands as it is."""
    text = clean((card or {}).get("text"), 160).rstrip(".")
    if not text:
        return "A question"
    if text.endswith("?"):
        return "The question “%s”" % text
    return text


def state_words(state: dict, count: dict, now: float) -> Dict[str, str]:
    """``{"label", "reason"}`` for a State from :func:`projects_facts.project_state`."""
    word = state.get("word")
    why = state.get("why")
    since = float(state.get("since") or 0.0)
    if word == "done":
        label = "Done %s" % day(since) if since else "Done"
        return {"label": label, "reason": "All %d points true." % count["of"]}
    if word == "no_finish":
        if why == "proposed":
            n = int(state.get("whose_move", {}).get("proposed") or count["of"])
            return {
                "label": "No finish line yet",
                "reason": "A finish line of %d %s is proposed. Your move: say "
                "what done looks like, agreeing to it or changing it."
                % (n, "point" if n == 1 else "points"),
            }
        return {
            "label": "No finish line yet",
            "reason": "Nobody has said what done looks like. Your move: say it.",
        }
    if word == "you" and why == "start":
        return {
            "label": "Waiting on you",
            "reason": "The finish line is agreed and no session is on it yet. "
            "Your move: start one.",
        }
    if word == "you" and why == "ship":
        return {
            "label": "Waiting on you · %s" % age(now - since),
            "reason": "%s has work that is not merged yet. Your move: ship it."
            % _ship_name(state),
        }
    if word == "you" and why == "agreed":
        return {
            "label": "Waiting on you · %s" % age(now - since),
            "reason": "The finish line is agreed and no session has worked on it "
            "since. Your move: send one on it.",
        }
    if word == "you":
        if why == "agree":
            return {
                "label": "Waiting on you · %s" % age(now - since),
                "reason": "Every proposed point is true; the finish line waits "
                "for you to agree.",
            }
        return {
            "label": "Waiting on you · %s" % age(now - since),
            "reason": "%s waits for your answer." % card_words(state.get("card")),
        }
    if word == "other":
        w = state.get("wait") or {}
        who = clean(w.get("who"), 60)
        what = clean(w.get("what"), 160)
        asked = float(w.get("last_asked_at") or since)
        reason = "%s's move since %s ago" % (who, age(now - since))
        reason += ": %s." % what.rstrip(".") if what else "."
        reason += " Last asked %s ago." % age(now - asked)
        return {"label": "Waiting on %s" % who, "reason": reason}
    if word == "track":
        if why == "deploy_wait":
            return {"label": "On track", "reason": "Merged; the deploy is on its way."}
        working = state.get("working") or []
        names = [clean(s.get("title"), 60) for s in working[:3]]
        verb = "is" if len(working) == 1 else "are"
        return {
            "label": "On track",
            "reason": "%s %s working on it." % (and_list(names), verb),
        }
    if why == "late_deploy":
        reason = "Nobody's move: %s." % _late_words(state, now)
    else:
        left = count["of"] - count["true"]
        reason = "Nobody's move: no session is working on it and %d %s still open." % (
            left,
            "point is" if left == 1 else "points are",
        )
    return {"label": "Stuck", "reason": reason}


# --------------------------------------------------------------------------- #
# One project's page: the lede and the three boxes
# --------------------------------------------------------------------------- #
def _finish_fact(pid: str, now: float, at: float = 0.0) -> dict:
    return F.fact(
        "finish_line",
        "The finish line",
        at,
        now,
        opens={"hash": "#projects/%s/finish-line" % pid},
    )


def _quote(text: str) -> str:
    return "“%s”" % clean(text, 120).rstrip(".")


def _next_statement(statements: List[dict]) -> Optional[dict]:
    for want in ("false", "unchecked_since_deploy", "open", "not_provable"):
        for s in statements:
            if s.get("state") == want:
                return s
    return None


def next_words(statements: List[dict], state: dict, now: float) -> str:
    if state.get("word") == "done":
        return "Nothing comes next: it is done."
    if not statements:
        return "Next: say what will be true when this is done."
    if state.get("why") == "agree":
        return "Next: agree to the finish line."
    s = _next_statement(statements)
    if s is None:
        return "Next: agree to the finish line."
    q = _quote(s["text"])
    st = s.get("state")
    if st == "false":
        return "Next: %s failed its live check and needs a fix." % q
    if st == "unchecked_since_deploy":
        return "Next: %s needs a live check since the %s deploy." % (
            q,
            day(float(s.get("unchecked_since") or now)),
        )
    if st == "not_provable":
        return "Next: say how %s would be proven." % q
    needed = proof_needed(s.get("missing") or [])
    held = [str(t) for t in s.get("waits_on") or [] if t]
    if needed and held:
        # One piece merged, another not yet: name what is left.
        return "Next: %s. %s; %s %s not merged yet." % (
            q,
            needed,
            and_list(held),
            "is" if len(held) == 1 else "are",
        )
    return "Next: %s. %s." % (q, needed) if needed else "Next: %s." % q


def _first_sentence(pid: str, statements, count, state, now) -> dict:
    if not statements:
        return {
            "text": "No finish line yet.",
            "opens": _finish_fact(pid, now),
        }
    proofs = sorted(
        (p for s in statements for p in s.get("proof") or []),
        key=lambda p: p["at"],
    )
    newest = proofs[-1] if proofs else None
    if state.get("word") == "done":
        text = "Done: all %d points are true" % count["of"]
        if newest:
            text += "; the last proof came on %s" % day(newest["at"])
        return {
            "text": text + ".",
            "opens": newest["fact"] if newest else _finish_fact(pid, now),
        }
    kind = "proposed points" if count["proposed"] else "points"
    text = "%d of %d %s are true" % (count["true"], count["of"], kind)
    if newest:
        text += "; the newest proof: %s, %s ago" % (
            newest["text"],
            age(now - newest["at"]),
        )
    return {
        "text": text + ".",
        "opens": newest["fact"] if newest else _finish_fact(pid, now),
    }


def in_the_way_words(state: dict, count: dict, now: float) -> str:
    word = state.get("word")
    why = state.get("why")
    since = float(state.get("since") or 0.0)
    if word == "done":
        return "Nothing is in the way."
    if word == "you":
        if why == "agree":
            return (
                "Every proposed point is true; the finish line waits for you to agree."
            )
        if why == "start":
            return "In the way: no session is on it yet. Your move: start one."
        if why == "ship":
            return (
                "In the way: %s has work that is not merged yet. Your move: "
                "ship it." % _ship_name(state)
            )
        if why == "agreed":
            return (
                "In the way: no session has worked on it since the finish line "
                "was agreed %s ago. Your move: send one on it." % age(now - since)
            )
        return "In the way: %s. Your move, waiting %s." % (
            card_words(state.get("card")),
            age(now - since),
        )
    if word == "other":
        w = state.get("wait") or {}
        what = clean(w.get("what"), 160) or "their part"
        return "In the way: %s. %s's move since %s ago." % (
            what.rstrip("."),
            clean(w.get("who"), 60),
            age(now - since),
        )
    if word == "track":
        return "Nothing is in the way."
    return state_words(state, count, now)["reason"]


def _ship_name(state: dict) -> str:
    """The session whose work waits to ship, by name (else "Its session")."""
    return clean((state.get("ship") or {}).get("title"), 120) or "Its session"


def in_the_way_box(state: dict, count: dict, now: float) -> str:
    """The In the way box's text: what is in the way and how long, without
    the "In the way:" and "Your move" its head already says (the lede says
    the whole sentence once — whole-day judge, fault 13)."""
    word = state.get("word")
    since = float(state.get("since") or 0.0)
    if word == "you" and state.get("why") == "start":
        return "No session is on it yet."
    if word == "you" and state.get("why") == "ship":
        return "%s has work that is not merged yet." % _ship_name(state)
    if word == "you" and state.get("why") == "agreed":
        return "No session has worked on it since it was agreed, %s ago." % age(
            now - since
        )
    if word == "you" and state.get("why") != "agree":
        return "%s, waiting %s." % (card_words(state.get("card")), age(now - since))
    if word == "other":
        w = state.get("wait") or {}
        what = clean(w.get("what"), 160) or "Their part"
        return "%s, since %s ago." % (
            what.rstrip(".")[:1].upper() + what.rstrip(".")[1:],
            age(now - since),
        )
    return in_the_way_words(state, count, now)


def box_words(text: str, head: str) -> str:
    """``text`` without the ``head`` its box's heading already says ("Next:
    say what…" → "Say what…")."""
    if text.startswith(head):
        rest = text[len(head) :]
        return rest[:1].upper() + rest[1:]
    return text


def route_words(route: Optional[dict]) -> str:
    """``"Ship the dashboard: step 2 of 3, Let CI settle"`` ("" for none);
    a one-stop route has no position."""
    if not route:
        return ""
    plan = clean(route.get("plan"), 80) or "Its route"
    n, total = int(route.get("n") or 0), int(route.get("total") or 0)
    where = "step %d of %d" % (n, total) if total > 1 and n else ""
    step = clean(route.get("step"), 80)
    if where and step:
        where += ", " + step
    elif step:
        where = step
    return "%s: %s" % (plan, where) if where else plan


def now_words(facts: List[dict]) -> str:
    working = [s for s in facts if s.get("working")]
    routed = [s for s in facts if s.get("route")]
    # The route's place ("step 2 of 3"), where the bottom bar and the phone
    # already show it (fault 13): the working session's own first.
    lead = next((s for s in working if s.get("route")), routed[0] if routed else None)
    route = route_words(lead.get("route")) if lead else ""
    if not working:
        return (
            "Nothing is working on it now; %s." % route
            if route
            else "Nothing is happening now."
        )
    names = [clean(s.get("title"), 60) for s in working[:3]]
    more = len(working) - len(names)
    if more > 0:
        names.append("%d more" % more)
    text = "%s %s working." % (and_list(names), "is" if len(working) == 1 else "are")
    return "%s %s." % (text, route) if route else text


def lede(
    pid: str,
    statements: List[dict],
    count: dict,
    state: dict,
    facts: List[dict],
    now: float,
) -> dict:
    """The three sentences to read out loud (§3): the state with what is
    true, what is in the way and whose move it is, what comes next. Each
    opens its evidence. Never "since you told …" (that is Tell's)."""
    first = _first_sentence(pid, statements, count, state, now)
    second = {"text": in_the_way_words(state, count, now), "opens": state["fact"]}
    nxt = _next_statement(statements)
    third_opens = (
        F.fact(
            "statement",
            nxt["text"],
            0.0,
            now,
            opens={"hash": "#projects/%s/finish-line/%s" % (pid, nxt["id"])},
        )
        if nxt
        else _finish_fact(pid, now)
    )
    third = {"text": next_words(statements, state, now), "opens": third_opens}
    for sentence in (first, second, third):
        if not (sentence["opens"] or {}).get("open"):
            sentence["opens"] = dict(
                sentence["opens"] or _finish_fact(pid, now),
                open={"hash": "#projects/%s" % pid},
            )
    heard = [float(s.get("heard_at") or 0) for s in facts if s.get("heard_at")]
    oldest = max((now - h for h in heard), default=0.0)
    written = sum(len(s.get("proof") or []) for s in statements) + len(facts)
    return {
        "sentences": [first, second, third],
        "written_from": written,
        "at": now,
        "oldest_age_s": int(max(0.0, oldest)),
        "by": "template",
        "foot": lede_foot(written, now, oldest, facts),
    }


def span_words(seconds: float) -> str:
    """ "1 min", "2 h", "3 d": a length of time, never "ago"."""
    s = max(0.0, float(seconds or 0))
    if s < 3600:
        return "%d min" % max(1, int(s // 60))
    if s < 86400:
        return "%d h" % int(s // 3600)
    return "%d d" % int(s // 86400)


def age_words(at: float, now: float) -> str:
    """ "just now", "6 min ago", "2 h ago", "3 d ago"; "" with no time."""
    if not at or at <= 0:
        return ""
    if now - at < 60:
        return "just now"
    return span_words(now - at) + " ago"


def day_words(at: float, now: float) -> str:
    """ "today 14:20", "yesterday 09:05", "27 Dec" (the server's local
    time); "" with no time."""
    if not at or at <= 0:
        return ""
    t, n = time.localtime(at), time.localtime(now)
    if (t.tm_year, t.tm_yday) == (n.tm_year, n.tm_yday):
        return "today %s" % time.strftime("%H:%M", t)
    y = time.localtime(now - 86400)
    if (t.tm_year, t.tm_yday) == (y.tm_year, y.tm_yday):
        return "yesterday %s" % time.strftime("%H:%M", t)
    return "%d %s" % (t.tm_mday, time.strftime("%b", t))


def lede_foot(written: int, now: float, oldest: float, facts: List[dict]) -> str:
    """ "Written from 11 facts, 14:20 · nothing older than 2 h", and when a
    computer is not answering: "· as of 3 h ago (mac-mini is off)"."""
    text = "Written from %d fact%s, %s" % (
        written,
        "" if written == 1 else "s",
        time.strftime("%H:%M", time.localtime(now)),
    )
    if oldest >= 60:
        text += " · nothing older than %s" % span_words(oldest)
    quiet = [s for s in facts if s.get("quiet")]
    if quiet:
        heard = min(float(s.get("heard_at") or 0) or now for s in quiet)
        devices = sorted({clean(s.get("device_label"), 40) for s in quiet} - {""})[:2]
        text += " · as of %s" % (age_words(heard, now) or "a while ago")
        if devices:
            text += " (%s %s off)" % (
                and_list(devices),
                "is" if len(devices) == 1 else "are",
            )
    return text


# --------------------------------------------------------------------------- #
# The line on a card or a row
# --------------------------------------------------------------------------- #
def behind(n: int, statements: List[dict], waiting: List[str]) -> str:
    """What waits behind statement ``n`` (1-based): "The last thing before
    it is done. Sam waits for it." / "2 more points wait behind it."."""
    open_after = [s for s in statements if s.get("n") != n and s.get("state") != "true"]
    if not open_after:
        text = "The last thing before it is done."
    elif len(open_after) == 1:
        text = "1 more point waits behind it."
    else:
        text = "%d more points wait behind it." % len(open_after)
    names = [clean(w, 60) for w in waiting if w]
    if names:
        text += " %s %s for it." % (
            and_list(names),
            "waits" if len(names) == 1 else "wait",
        )
    return text


# --------------------------------------------------------------------------- #
# People: who waits for it, from a ticket or a prompt (design §4)
# --------------------------------------------------------------------------- #
_NAME = r"([A-Z][a-z]{1,20}(?: [A-Z][a-z]{1,20})?)"
#: "tell Sam", "Sam asked", "requested by Sam" (the name capitalised as typed).
_PEOPLE_RX = [
    re.compile(
        r"\b(?:[Tt]ell|[Aa]sk|[Pp]ing|[Uu]pdate|[Ss]how|[Ll]et) " + _NAME + r"\b"
    ),
    re.compile(
        r"\b(?:[Rr]equested|[Rr]eported|[Aa]sked|[Rr]aised|[Ff]iled) by "
        + _NAME
        + r"\b"
    ),
    re.compile(
        r"(?<![.!?] )(?<!^)\b"
        + _NAME
        + r" (?:asked|wants|needs|is waiting|waits|requested|reported|raised)\b"
    ),
]
#: Capitalised words that are not people.
_NOT_NAMES = frozenset(
    """I We You He She They It This That These Those The A An And But Or So If
    When Then Please Thanks Hi Hello Hey Dear Team Everyone Nobody Somebody
    Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February
    March April May June July August September October November December
    MindFlock Claude Fix Add Make Build Ship Update Remove Check Test Move
    Write Read Use Let Show Tell Ask Ping Support Sales Product Design QA
    Engineering Marketing Finance Ops Legal Customer Customers User Users
    Admin Admins Me Us Them Him Her CI PR API UI UX""".split()
)
_ROLE_RX = re.compile(
    r"\s*(?:\(([a-z][a-z ]{1,30})\)|,? from (?:the )?([a-z]{2,20})(?: team)?\b)"
)


def people_from(text: str) -> List[dict]:
    """The people a ticket's or prompt's words name as waiting for the work:
    "tell Sam", "Sam asked for", "requested by Sam (support)" →
    ``[{"name": "Sam", "role": "support"}]``. Only those plain forms; a
    capitalised word that is not a name (a weekday, "Fix", "Support") never
    counts. At most 5. None from a line MindFlock wrote."""
    if system_line(text):
        return []
    text = clean(text, 4000)
    out: List[dict] = []
    seen = set()
    for rx in _PEOPLE_RX:
        for m in rx.finditer(text):
            name = m.group(1)
            words = name.split()
            if words[0] in _NOT_NAMES:
                continue
            if len(words) > 1 and words[1] in _NOT_NAMES:
                name = words[0]
            if name in seen:
                continue
            seen.add(name)
            person = {"name": name}
            role = _ROLE_RX.match(text, m.end(1))
            if role:
                person["role"] = (role.group(1) or role.group(2) or "").strip()
            out.append(person)
    return out[:5]


# --------------------------------------------------------------------------- #
# Tell: a draft a person would really send (MindFlock never sends it)
# --------------------------------------------------------------------------- #
def _sentence(text: str) -> str:
    text = clean(text, 300).rstrip(" .")
    return text[:1].upper() + text[1:] if text else ""


def told_way(state: dict) -> str:
    """What is in the way, said to the person who waits (never "your
    move", which is the reader's): "it waits on one decision from me"."""
    word = state.get("word")
    if word == "you":
        return "it waits on one decision from me"
    if word == "other":
        who = (state.get("whose_move") or {}).get("who")
        return "it waits on %s" % clean(who, 60) if who else "it waits on someone else"
    return "it is stuck right now"


def tell_draft(
    person: str,
    project: str,
    done: List[str],
    in_the_way: List[str],
    count: Tuple[int, int, bool],
    next_text: str,
    told_before: bool,
    when: str = "",
) -> str:
    """Two to four sentences to copy: a greeting with the project, what is
    done since the last update (or that nothing is), what is in the way,
    and when it will be done (``when``, :func:`estimate_told`) or else how
    far it is or what comes next."""
    true_n, of_n, proposed = count
    first = clean(person, 60).split(" ")[0] or "there"
    out = ["Hi %s, a quick update on %s." % (first, clean(project, NAME_CHARS))]
    done = [_sentence(t) for t in done if t][:3]
    since = "since my last update" if told_before else "so far"
    if done:
        if len(done) == 1:
            out.append("Done %s: %s." % (since, done[0]))
        else:
            out.append("Done %s: %s." % (since, "; ".join(done)))
    elif told_before:
        out.append("Nothing new is finished since my last update.")
    way = [_sentence(t) for t in in_the_way if t][:1]
    if way:
        out.append("%s." % way[0])
    if of_n and true_n >= of_n:
        out.append("That was the last part: it is all done.")
    elif when:
        out = out[:3] + [clean(when, 300)]
    elif len(out) < 4 and next_text:
        out.append("Next: %s." % _sentence(next_text))
    elif len(out) < 4 and of_n:
        out.append(
            "That makes %d of %d %s done."
            % (true_n, of_n, "planned parts" if proposed else "parts")
        )
    if len(out) < 2:
        out.append("More soon.")
    return " ".join(out[:4])


#: A card's "If you don't answer" when nothing is known to wait with it.
IF_NO_ANSWER = "Nothing happens, it waits."


def if_no_answer(n: int, proposed: bool, names: List[str]) -> str:
    """The whole "If you don't answer" sentence: "Nothing happens, it waits.
    Point 5 waits with it, and so does Sam." (``n`` 0: no open point)."""
    if not n:
        return IF_NO_ANSWER
    point = ("Proposed point %d" if proposed else "Point %d") % n
    names = [clean(x, 60) for x in names if x][:3]
    text = "%s %s waits with it" % (IF_NO_ANSWER, point)
    if names:
        text += ", and so %s %s" % (
            "does" if len(names) == 1 else "do",
            and_list(names),
        )
    return text + "."


def if_no_answer_finish() -> str:
    return IF_NO_ANSWER + " The finish line stays proposed."


def reminder(who: str, what: str) -> str:
    """A reminder ready to copy (never sent by MindFlock)."""
    who = clean(who, 60)
    what = clean(what, 200).rstrip(".")
    return "Hi %s, a quick reminder: %s. Thank you!" % (who, what or "your part")


def joined_why(how: str, words: str = "") -> str:
    if how == "topic":
        return (
            "Joined because its topic matches %s" % _quote(words)
            if words
            else "Joined because its topic matches"
        )
    if how == "prompt":
        return (
            "Joined because your prompt matches %s" % _quote(words)
            if words
            else "Joined because your prompt matches"
        )
    return ""


def offer_why(reasons: List[str], devices: int) -> str:
    """ "Same team run, same branch prefix, 2 computers"."""
    parts = list(dict.fromkeys(r for r in reasons if r))
    if devices > 1:
        parts.append("%d computers" % devices)
    text = ", ".join(parts)
    return text[:1].upper() + text[1:] if text else ""


# --------------------------------------------------------------------------- #
# The finish line, proposed
# --------------------------------------------------------------------------- #
#: A first prompt MindFlock wrote itself ("[Files from MindFlock: session
#: …", "[Handoff from MindFlock: …", "[MindFlock message …"): none of it is
#: the person's words, so no name, finish line or person comes from it.
_SYSTEM_LINE_RX = re.compile(r"^\s*\[[^\]\n]{0,40}\bMindFlock\b")

#: A folder named by MindFlock, not by a person: a received transfer
#: (``20270102-101500-9f3a2b1c``), a bare hex id or a UUID.
_ID_FOLDER_RX = re.compile(
    r"^(?:\d{8}-\d{6}-[0-9a-f]{8}|[0-9a-f]{12,}"
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$",
    re.I,
)


def system_line(text: Any) -> bool:
    """Whether ``text`` starts with a line MindFlock wrote, not a person."""
    return bool(_SYSTEM_LINE_RX.match(str(text or "")))


def folder_name(name: Any) -> str:
    """``name`` when a person would recognise it as a folder's name, else
    "" (an id MindFlock made up names nothing anyone knows)."""
    name = clean(name, 80)
    return "" if _ID_FOLDER_RX.match(name) else name


def gist(prompt: str, limit: int = STATEMENT_CHARS) -> str:
    """The first sentence of a prompt, cleaned: the template statement.
    Nothing from a prompt MindFlock wrote (:func:`system_line`)."""
    if system_line(prompt):
        return ""
    text = clean(prompt, 2000)
    first = _SENTENCE_RX.split(text, 1)[0] if text else ""
    first = first.strip().rstrip(".!?:;,")
    if not first:
        return ""
    first = clean(first, limit)
    return first[:1].upper() + first[1:]


#: Words a name never ends on ("Add a toggle to the" reads cut off).
_SMALL_WORDS = frozenset(
    "a an the to of for and or with in on at by from into it its as".split()
)

_BREAK_RX = re.compile(r"\s*(?::|;|,|\s-\s|\s–\s|\(|\bso that\b|\bbecause\b)\s*")

#: A name stops at the first phrase, and before a second action.
_NAME_BREAK_RX = re.compile(
    r"\s*(?::|;|,|\s-\s|\s–\s|\(|\bso that\b|\bbecause\b|\band\b|\bthen\b)\s*"
)

#: The question a finish line starts from when no plain rule turns the
#: prompt into a claim (the prompt's words are offered as a start).
FINISH_QUESTION = "What will be true when this is done?"

#: Orders a plain rule turns into what will be true: verb -> past participle.
#: Only these, and only with a short, plain object (see :func:`claim_from`).
_ORDERS = {
    "fix": "fixed",
    "add": "added",
    "remove": "removed",
    "delete": "deleted",
    "update": "updated",
    "upgrade": "upgraded",
    "bump": "bumped",
    "rename": "renamed",
    "move": "moved",
    "replace": "replaced",
    "document": "documented",
    "implement": "implemented",
    "enable": "enabled",
    "disable": "disabled",
    "support": "supported",
    "migrate": "migrated",
    "deploy": "deployed",
    "ship": "shipped",
    "translate": "translated",
    "hide": "hidden",
    "drop": "dropped",
    "restore": "restored",
    "refactor": "refactored",
    "build": "built",
    "write": "written",
    "create": "created",
}
#: An object holding one of these is no plain noun phrase (a clause, a
#: second action, a pronoun only the prompt's reader can resolve).
_NOT_PLAIN = frozenset(
    (
        "and or then so that which who what if when why how whether but because "
        "until unless while it this these those them they everything something "
        "anything stuff things me us you we i make run see check find try use "
        "let get keep look figure work please also"
    ).split()
) | frozenset(_ORDERS)
#: Where the object's noun phrase ends and its place begins ("the login
#: redirect | on mobile"). Not "of": it belongs to the noun ("the size of").
_PLACE_WORDS = frozenset("to on in for from with into under at by inside".split())
_ARTICLES = frozenset("a an the".split())


def _order_parts(sentence: str) -> Optional[Tuple[str, List[str], List[str]]]:
    """``(participle, noun phrase words, place words)`` when ``sentence`` is a
    plain order ("Fix the login redirect on mobile"), else None."""
    words = sentence.split()
    if len(words) < 2 or len(words) > 11:
        return None
    verb = words[0].lower()
    if verb not in _ORDERS or any(ch in sentence for ch in '?"`/*'):
        return None
    rest = words[1:]
    if any(w.lower().strip(".,'") in _NOT_PLAIN for w in rest):
        return None
    cut = next((i for i, w in enumerate(rest) if w.lower() in _PLACE_WORDS), len(rest))
    head, place = rest[:cut], rest[cut:]
    noun = [w for w in head if w.lower() not in _ARTICLES]
    if not noun or len(place) == 1:
        return None
    return _ORDERS[verb], head, place


#: What "make X …" or "speed up X" can end on: a comparison or a plain
#: quality, read only from these ("Make the login page load faster").
_BETTER = frozenset(
    (
        "faster quicker smaller bigger larger shorter longer clearer simpler "
        "easier lighter darker brighter safer cleaner smoother sharper wider "
        "narrower taller louder quieter stronger better readable accessible "
        "responsive optional configurable consistent visible sticky clickable "
        "searchable sortable"
    ).split()
)
#: The verb a quality may follow ("load faster", "run quicker").
_DOES = frozenset("load run start open render respond scroll build sync".split())


def _made_parts(sentence: str) -> Optional[Tuple[List[str], List[str], str]]:
    """``(noun phrase words, verb words, quality)`` of "Make the login page
    load faster" (``["the", "login", "page"], ["load"], "faster"``), "Make
    the font bigger" and "Speed up the login page" (quality "faster");
    None for anything else. The noun phrase is plain: one to four words,
    no pronoun, no second action."""
    words = sentence.split()
    if len(words) < 3 or len(words) > 9 or any(ch in sentence for ch in '?"`/*:'):
        return None
    low = [w.lower().strip(".,!") for w in words]
    if low[:2] == ["speed", "up"]:
        head, does, quality = words[2:], [], "faster"
    elif low[0] == "make" and low[-1] in _BETTER:
        quality = low[-1]
        does = [words[-2]] if low[-2] in _DOES else []
        head = words[1 : len(words) - 1 - len(does)]
    else:
        return None
    noun = [w for w in head if w.lower() not in _ARTICLES]
    if not 1 <= len(noun) <= 4:
        return None
    if any(w.lower().strip(".,'") in _NOT_PLAIN | _PLACE_WORDS for w in head):
        return None
    return head, does, quality


def _does(verb: str) -> str:
    """ "load" -> "loads", "sync" -> "syncs", "refresh" -> "refreshes"."""
    v = verb.lower()
    return v + "es" if v.endswith(("s", "sh", "ch", "x")) else v + "s"


def claim_from(sentence: str) -> str:
    """What will be true when the order in ``sentence`` is done, by a plain
    rule only: "Fix the login redirect on mobile" -> "The login redirect is
    fixed on mobile". ``""`` when the rule cannot do it safely (the caller
    then asks :data:`FINISH_QUESTION` instead of proposing a clumsy claim)."""
    plain = clean(sentence, STATEMENT_CHARS).rstrip(".!")
    made = _made_parts(plain)
    if made is not None:
        # "Make the login page load faster" -> "The login page loads faster".
        head, does, quality = made
        tail = [_does(does[0]), quality] if does else [_be(head), quality]
        text = " ".join(head + tail)
        return text[:1].upper() + text[1:]
    parts = _order_parts(plain)
    if parts is None:
        return ""
    participle, head, place = parts
    text = " ".join(head + [_be(head), participle] + place)
    return text[:1].upper() + text[1:]


def _be(head: List[str]) -> str:
    """ "are" after a plural noun phrase ("flaky tests"), else "is"."""
    last = head[-1].lower()
    plural = last.endswith("s") and not last.endswith(("ss", "us", "is", "ics"))
    return "are" if plural else "is"


def _whole_words(text: str) -> str:
    """The first phrase whole when it is short (up to 7 words), else its
    first 5 words, never ending on a small word unless that leaves one."""
    words = text.split()
    if len(words) > 7:
        words = words[:5]
    while len(words) > 2 and words[-1].lower().strip(".,") in _SMALL_WORDS:
        words.pop()
    return " ".join(words).rstrip(".,;:")


def name_from(prompt: str, repo: str = "") -> str:
    """A project name from a prompt: the short noun phrase of a plain order
    ("Fix the login redirect on mobile" -> "Login redirect"), else the
    repository's name alone ("shop": a prompt's first words made poor names
    on the owner's check, and a person renames in one click); with no
    repository, the prompt's first words, whole words only, never ending on
    a small word. A repository named by an id is no name
    (:func:`folder_name`)."""
    repo = folder_name(repo)
    text = gist(prompt, 200)
    if not text:
        return clean(repo, NAME_CHARS)
    made = _made_parts(text)
    if made is not None:
        # "Make the login page load faster" -> "Faster login page".
        noun = " ".join(w for w in made[0] if w.lower() not in _ARTICLES)
        return clean(made[2][:1].upper() + made[2][1:] + " " + noun, NAME_CHARS)
    parts = _order_parts(text)
    if parts is not None:
        noun = [w for w in parts[1] if w.lower() not in _ARTICLES]
        if len(noun) >= 2:
            name = " ".join(noun[:6])
            return clean(name[:1].upper() + name[1:], NAME_CHARS)
    repo = clean(repo, 40)
    if repo:
        return clean(repo, NAME_CHARS)
    head = _NAME_BREAK_RX.split(text, 1)[0].strip()
    if len(head.split()) < 2:  # "Search and replace": "and" is in the name
        head = _BREAK_RX.split(text, 1)[0].strip() or text
    return clean(_whole_words(head), NAME_CHARS)


def statements_from_prompt(prompt: str, kinds: List[str]) -> List[dict]:
    """The template finish line from the first prompt: one statement, what
    will be true when the prompt's order is done, proven by ``kinds``; none
    when no plain rule says it safely (:func:`finish_question` asks then)."""
    first = gist(prompt)
    text = claim_from(first) if _fits(first) else ""
    if not text or not kinds:
        return []
    return [{"text": text, "proof_kinds": list(kinds)}]


def finish_question(prompt: str) -> dict:
    """``{"question", "start"}``: what the page asks when there is no
    finish line, with the prompt's own words as a start (may be empty)."""
    return {"question": FINISH_QUESTION, "start": gist(prompt) or ""}


def _fits(text: str) -> bool:
    return bool(text) and not text.endswith("…")


def statements_from_report(report: dict, kinds: List[str]) -> List[dict]:
    """From the first report: each claim with evidence becomes a proposed
    statement, proven by tests with evidence plus ``kinds``; each how-to-
    check item by "you say it works"."""
    out: List[dict] = []
    for c in report.get("claims") or []:
        if not isinstance(c, dict):
            continue
        text = _as_claim(gist(c.get("text") or ""))
        if text and str(c.get("evidence") or "").strip():
            out.append(
                {"text": text, "proof_kinds": F.valid_kinds(["test"] + list(kinds))}
            )
    for h in report.get("how_to_check") or []:
        if not isinstance(h, dict):
            continue
        text = _as_claim(gist(h.get("expect") or h.get("text") or ""))
        if text:
            out.append({"text": text, "proof_kinds": ["you_said"]})
    return out[:MAX_PROPOSED]


def _as_claim(text: str) -> str:
    """A report's line as a statement: kept when it already says what is
    true, turned by the plain rule when it is an order, dropped when it is
    an order the rule cannot turn or was cut to fit (never a clumsy claim)."""
    if not _fits(text):
        return ""
    first = text.split(" ", 1)[0].lower()
    if first in _ORDERS or first in _NOT_PLAIN:
        return claim_from(text)
    return text


# --------------------------------------------------------------------------- #
# The model, only to propose a sharper finish line
# --------------------------------------------------------------------------- #
#: One proposal per project at most this often (the design's 10 min debounce).
MODEL_DEBOUNCE_S = 600.0
_MODEL_LOCK = threading.Lock()
_MODEL_STATE: Dict[str, object] = {"calls": [], "last": {}, "in_flight": 0}

MODEL_PROMPT = (
    "Rewrite this piece of work as at most {n} short, plain statements that "
    "are each true only when proven. Say nothing that is not in the text.\n"
    "One per line, as: statement | proof\n"
    "proof is one or more of: merged, deployed, checked_live, you_said, test\n\n"
    "Text:\n{text}\n"
)


def accept_model_lines(answer: str, source: str) -> List[dict]:
    """The statements in a model's ``answer``, or ``[]`` when any line fails
    the check: each needs a known proof kind, and every number in it must be
    in ``source`` (the model may only reword)."""
    out: List[dict] = []
    nums = set(_NUM_RX.findall(source or ""))
    for line in str(answer or "").splitlines():
        line = line.strip().lstrip("-*• ").strip()
        if not line:
            continue
        if "|" not in line:
            return []
        text, _, kinds = line.rpartition("|")
        text = clean(text, STATEMENT_CHARS).rstrip(".")
        valid = F.valid_kinds(k.strip() for k in re.split(r"[,\s]+", kinds))
        if not text or not valid:
            return []
        if any(n not in nums for n in _NUM_RX.findall(text)):
            return []
        out.append({"text": text, "proof_kinds": valid})
    return out[:MAX_PROPOSED]


def model_on() -> bool:
    """Whether the cheap model may be asked (``session_purpose``'s switch
    and probe; never under tests)."""
    try:
        from backend.web.core import session_purpose as _sp

        return bool(_sp.enabled()) and not _sp._guarded()
    except Exception:  # noqa: BLE001
        return False


def _claim(key: str, now: float) -> bool:
    from backend.web.core import session_purpose as _sp

    with _MODEL_LOCK:
        calls = [t for t in _MODEL_STATE["calls"] if now - t < 60.0]  # type: ignore[union-attr]
        last = _MODEL_STATE["last"]  # type: ignore[assignment]
        if len(calls) >= _sp.MAX_PER_MINUTE:
            return False
        if int(_MODEL_STATE["in_flight"]) >= _sp.MAX_IN_FLIGHT:  # type: ignore[arg-type]
            return False
        if now - float(last.get(key, 0.0)) < MODEL_DEBOUNCE_S:  # type: ignore[union-attr]
            return False
        calls.append(now)
        _MODEL_STATE["calls"] = calls
        last[key] = now  # type: ignore[index]
        _MODEL_STATE["in_flight"] = int(_MODEL_STATE["in_flight"]) + 1  # type: ignore[arg-type]
        return True


def model_statements(key: str, source: str) -> List[dict]:
    """A sharper finish line from the cheapest model rung, or ``[]`` (model
    off, over its limits, failed, or said something the source does not).
    Blocking: call it off the event loop."""
    if not model_on() or not source.strip():
        return []
    if not _claim(key, time.time()):
        return []
    try:
        from backend.web.core import commit_message as _cm
        from backend.web.core import session_purpose as _sp

        prompt = MODEL_PROMPT.format(n=MAX_PROPOSED, text=clean(source, 1200))
        argv = _sp._argv(prompt)
        if not argv:
            return []
        answer = _cm._run(argv, _cm.neutral_cwd(), _sp.TIMEOUT_S)
        return accept_model_lines(answer, source)
    except Exception:  # noqa: BLE001 — the template stands
        return []
    finally:
        with _MODEL_LOCK:
            _MODEL_STATE["in_flight"] = max(0, int(_MODEL_STATE["in_flight"]) - 1)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# When it will be done
# --------------------------------------------------------------------------- #
def long_span(seconds: float) -> str:
    """A length of time read aloud: "under an hour", "5 hours", "1 day",
    "4 days", "3 weeks"."""
    s = max(0.0, float(seconds or 0))
    if s < 3600:
        return "under an hour"
    if s < 20 * 3600:
        n = max(1, int(round(s / 3600)))
        return "%d hour%s" % (n, "" if n == 1 else "s")
    if s < 14 * 86400:
        n = max(1, int(round(s / 86400)))
        return "%d day%s" % (n, "" if n == 1 else "s")
    n = max(2, int(round(s / (7 * 86400))))
    return "%d weeks" % n


def _how_long(seconds: float) -> str:
    span = long_span(seconds)
    return "Under an hour" if span == "under an hour" else "About " + span


def _pts(n: int, proposed: bool) -> str:
    word = "point" if n == 1 else "points"
    return ("proposed " + word) if proposed else word


def estimate_words(est: dict) -> Dict[str, str]:
    """``{short, basis, text}``: "About 3 days after you answer" · "2 of 6
    points met in 4 days of work; 1 point has waited on you for 2 days".
    Never a bare date, and never a guess where there is no pace."""
    kind = est.get("kind")
    met, of = int(est.get("met") or 0), int(est.get("of") or 0)
    proposed = bool(est.get("proposed"))
    yours = est.get("yours") or {}
    yp = int(yours.get("points") or 0)
    wait = ""
    if yp:
        wait = "%d %s %s waited on you for %s" % (
            yp,
            "point" if yp == 1 else "points",
            "has" if yp == 1 else "have",
            long_span(yours.get("waited_s") or 0),
        )
    unprov = [n for n in est.get("unprovable") or [] if n]
    never = ""
    if unprov:
        never = "%s %s no way to be proven yet, so %s" % (
            (
                ("point %d" % unprov[0])
                if len(unprov) == 1
                else ("points " + and_list([str(n) for n in unprov]))
            ),
            "has" if len(unprov) == 1 else "have",
            "it never counts" if len(unprov) == 1 else "they never count",
        )
    if kind == "no_finish":
        short, basis = "No estimate yet", "there is no finish line to measure against"
    elif kind == "done":
        short = "Done"
        basis = "all %d %s met in %s" % (
            of,
            _pts(of, proposed),
            long_span(est.get("spent_s") or 0),
        )
    elif kind == "no_point":
        short = "No estimate yet"
        basis = "no point has been met"
        if wait:
            basis += "; " + wait
    elif kind == "stalled":
        short = "No estimate now"
        basis = "%d of %d %s met, then nothing moved for %s" % (
            met,
            of,
            _pts(of, proposed),
            long_span(est.get("quiet_s") or 0),
        )
    else:
        short = _how_long(est.get("left_s") or 0)
        if wait:
            short += " after you answer"
            basis = "%d of %d %s met in %s of work; %s" % (
                met,
                of,
                _pts(of, proposed),
                long_span(est.get("work_s") or 0),
                wait,
            )
        else:
            basis = "%d of %d %s met in %s" % (
                met,
                of,
                _pts(of, proposed),
                long_span(est.get("spent_s") or 0),
            )
    if never and kind in ("days", "stalled", "no_point"):
        basis += "; " + never
    return {"short": short, "basis": basis, "text": "%s: %s." % (short, basis)}


def estimate_told(est: dict) -> str:
    """The estimate in the person's own voice, for the Tell draft ("waits on
    you" is "waits on me" there); "" when the draft already says it is done."""
    kind = est.get("kind")
    met, of = int(est.get("met") or 0), int(est.get("of") or 0)
    parts = "planned parts" if est.get("proposed") else "parts"
    if kind == "done":
        return ""
    if kind == "no_finish":
        return "I can't give a date yet: we haven't agreed what done looks like."
    if kind == "no_point":
        return "I can't give a date yet: no part is done so far."
    if kind == "stalled":
        return "I can't give a date right now: nothing has moved for %s." % long_span(
            est.get("quiet_s") or 0
        )
    how = _how_long(est.get("left_s") or 0)
    how = how[0].lower() + how[1:]
    if int((est.get("yours") or {}).get("points") or 0):
        return (
            "My estimate is %s once I answer what is waiting on me: %d of %d %s are done after %s of work."
            % (how, met, of, parts, long_span(est.get("work_s") or 0))
        )
    return "My estimate is %s: %d of %d %s are done after %s." % (
        how,
        met,
        of,
        parts,
        long_span(est.get("spent_s") or 0),
    )
