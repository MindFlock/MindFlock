"""Projects: the rules over facts (PROJECTS-DESIGN.md §2, §3, §9).

Pure functions. ``core.projects`` gathers the facts (session rows, cards,
open work, live checks, reports) into plain dicts and hands them in; nothing
here reads a file, a clock or the network. Every word and count on the page
comes from these rules; ``core.projects_words`` only puts them into
sentences.

A *session fact* is one dict per session in a project::

    {lineage_id, title, device, device_label, heard_at, quiet,
     working, repo, task, pr: {number, url} | None,
     merged_at, deployed_at, deploy_until, deploy_failed,
     check: {state, at, detail, evidence} | None, live: True | False | None,
     you_said_at, card: {id, at, hash, kind, text} | None,
     waiting_on: [{who, since, last_asked_at, what}],
     report: {at, status, claims: [{text, evidence, how}]} | None,
     route: {plan, n, total, kind} | None, touched_at}

``live`` is whether the session's repository runs anywhere a live check can
reach: True (it runs), False (it runs nowhere), None (not set up / unknown).

The state words are checked in a fixed order and the first that applies
wins (§3): done, you, other, track, stuck. Stuck always means nobody's move,
after work went and stopped: a finish line agreed with nothing moved since
waits on you to send a session on it.
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

#: What can prove a statement, in the order a chip lists them.
PROOF_KINDS = ("merged", "deployed", "checked_live", "you_said", "test")
#: The state words, in the order the list sorts them. ``no_finish``: nobody
#: has said what done looks like yet (no agreed finish line) and nothing is
#: working: the person's move, never "Stuck".
WORDS = ("stuck", "you", "no_finish", "other", "track", "done")
#: A statement's states.
STATEMENT_STATES = (
    "true",
    "open",
    "false",
    "unchecked_since_deploy",
    "not_provable",
)

_TESTS_RX = re.compile(
    r"\b(\d[\d,]*)\s+(?:tests?\s+)?(?:pass(?:ed|es)?|passing)\b", re.IGNORECASE
)
_OF_RX = re.compile(r"\b(\d[\d,]*)\s+of\s+(\d[\d,]*)\s+([a-z]+)\b", re.IGNORECASE)
_SECONDS_RX = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(ms|s|seconds?)\b(?:\s+for\s+(\d[\d,]*\s+[a-z]+))?",
    re.IGNORECASE,
)
_STATEMENT_ID_RX = re.compile(r"\bs-[0-9a-f]{8}\b")


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def age_s(at: float, now: float) -> int:
    return max(0, int(now - at)) if at else 0


def fact(
    kind: str,
    text: str,
    at: float,
    now: float,
    sess: Optional[dict] = None,
    opens: Optional[dict] = None,
) -> dict:
    """The Fact shape: ``{id, kind, text, at, age_s, device, open}``."""
    lid = str((sess or {}).get("lineage_id") or "")
    if opens is None and lid:
        opens = {"session": lid}
    return {
        "id": "%s:%s" % (kind, lid) if lid else kind,
        "kind": kind,
        "text": text,
        "at": float(at or 0.0),
        "age_s": age_s(at, now),
        "device": (sess or {}).get("device_label") or None,
        "open": opens,
    }


def _num(text: str) -> int:
    return int(text.replace(",", ""))


def measured(text: str) -> Optional[dict]:
    """The measured number in a claim or a check's words, only when one is
    written there: ``{"value": 48, "unit": "tests pass"}``, ``{"value":
    1870, "unit": "of 1,870 amounts"}`` or ``{"value": 38, "unit": "s",
    "of": "24,000 rows"}``. Nothing is invented: no number, ``None``."""
    text = str(text or "")
    m = _TESTS_RX.search(text)
    if m:
        return {"value": _num(m.group(1)), "unit": "tests pass"}
    m = _OF_RX.search(text)
    if m:
        return {
            "value": _num(m.group(1)),
            "unit": "of %s %s" % (m.group(2), m.group(3).strip()),
        }
    m = _SECONDS_RX.search(text)
    if m:
        unit = "ms" if m.group(2).lower() == "ms" else "s"
        value = float(m.group(1))
        out = {"value": int(value) if value.is_integer() else value, "unit": unit}
        if m.group(3):
            out["of"] = m.group(3).strip()
        return out
    return None


def statement_ids_in(text: str) -> List[str]:
    return _STATEMENT_ID_RX.findall(str(text or ""))


def valid_kinds(kinds: Iterable) -> List[str]:
    """The known proof kinds of ``kinds``, in :data:`PROOF_KINDS` order."""
    want = {str(k) for k in (kinds or []) if isinstance(k, str)}
    return [k for k in PROOF_KINDS if k in want]


# --------------------------------------------------------------------------- #
# Proof
# --------------------------------------------------------------------------- #
def _pr_words(sess: dict) -> str:
    pr = sess.get("pr") or {}
    return "PR #%s" % pr["number"] if pr.get("number") else "its pull request"


def _proofs_of(sess: dict, sid: str, now: float) -> Dict[str, dict]:
    """Every proof one session gives: ``{kind: Proof}``."""
    out: Dict[str, dict] = {}
    title = str(sess.get("title") or "")
    pr = sess.get("pr") or {}
    if sess.get("merged_at"):
        opens = {"url": pr["url"]} if pr.get("url") else None
        f = fact(
            "merged",
            "Merged · %s" % _pr_words(sess),
            sess["merged_at"],
            now,
            sess,
            opens,
        )
        out["merged"] = {
            "kind": "merged",
            "text": f["text"],
            "at": f["at"],
            "by": title,
            "fact": f,
        }
    if sess.get("deployed_at"):
        f = fact("deployed", "Deployed", sess["deployed_at"], now, sess)
        out["deployed"] = {
            "kind": "deployed",
            "text": "Deployed",
            "at": f["at"],
            "by": title,
            "fact": f,
        }
    check = sess.get("check") or {}
    if check.get("state") == "passed" and check.get("at"):
        words = str(check.get("evidence") or check.get("detail") or "")
        f = fact("checked_live", "Checked live", check["at"], now, sess)
        proof = {
            "kind": "checked_live",
            "text": "Checked live",
            "at": f["at"],
            "by": "live check",
            "fact": f,
        }
        m = measured(words)
        if m:
            proof["result"] = m
        out["checked_live"] = proof
    if sess.get("you_said_at"):
        f = fact("you_said", "You said it works", sess["you_said_at"], now, sess)
        out["you_said"] = {
            "kind": "you_said",
            "text": "You said it works",
            "at": f["at"],
            "by": "you",
            "fact": f,
        }
    report = sess.get("report") or {}
    if report.get("at") and str(report.get("status") or "") == "done":
        claims = [c for c in report.get("claims") or [] if isinstance(c, dict)]
        named = [
            c
            for c in claims
            if sid in statement_ids_in("%s %s" % (c.get("text"), c.get("evidence")))
        ]
        pool = named or claims
        backed = [c for c in pool if str(c.get("evidence") or "").strip()]
        if backed:
            result = None
            for c in backed:
                result = measured(c.get("evidence")) or measured(c.get("text"))
                if result:
                    break
            f = fact("test", "Reported with evidence", report["at"], now, sess)
            proof = {
                "kind": "test",
                "text": "Reported with evidence",
                "at": f["at"],
                "by": title or "agent",
                "fact": f,
            }
            if result:
                proof["result"] = result
                if result.get("unit") == "tests pass":
                    proof["text"] = "%s tests pass" % result["value"]
            out["test"] = proof
    return out


def statement_view(
    stmt: dict,
    n: int,
    sessions: List[dict],
    now: float,
    agreed: bool,
    deployed_at: float = 0.0,
) -> dict:
    """One statement with its proof (the Statement shape of PROJECTS-API).

    ``sessions`` are the facts of the sessions that serve it; ``deployed_at``
    the newest deploy anywhere in the project (a deploy after the last live
    check means the check no longer holds)."""
    sid = str(stmt.get("id") or "")
    asked = valid_kinds(stmt.get("proof_kinds"))
    kinds = list(asked)
    notes: List[str] = []
    if "checked_live" in kinds and sessions:
        lives = [s.get("live") for s in sessions]
        if lives and all(v is False for v in lives):
            # §9: no live environment. Merged is the proof; the project is
            # never Done on a check that cannot happen.
            kinds = [k for k in kinds if k != "checked_live"]
            if "merged" not in kinds:
                kinds = ["merged"] + kinds
            repos = sorted({str(s.get("repo") or "") for s in sessions} - {""})
            notes.append(
                "No live check possible: %s runs nowhere · merged is the proof"
                % (", ".join(repos) or "this repository")
            )
    found: Dict[str, dict] = {}
    failed: Optional[dict] = None
    for sess in sessions:
        for kind, proof in _proofs_of(sess, sid, now).items():
            if kind not in found or proof["at"] > found[kind]["at"]:
                found[kind] = proof
        check = sess.get("check") or {}
        if check.get("state") == "failed" and check.get("at"):
            if failed is None or check["at"] > failed["at"]:
                failed = {"at": float(check["at"]), "sess": sess, "check": check}
    # The work is merged only when nothing serving the statement is still
    # being worked on, waits on an unmerged pull request or holds work not
    # merged yet (``unshipped``: committed or not, no pull request opened);
    # deployed only when every merged piece where the project runs has been
    # deployed. One merged session never proves a statement others still
    # work towards: a project of a merged session and one ready to review
    # read Done (second desktop walk).
    holding = [
        s
        for s in sessions
        if s.get("working")
        or (s.get("pr") and not s.get("merged_at"))
        or (s.get("unshipped") and not s.get("merged_at"))
    ]
    waits_on: List[str] = []
    if "merged" in found and holding:
        found.pop("merged")
        # Who holds it back, by name: "Proof needed: merged" beside a
        # session that reads Merged said nothing of what is left.
        waits_on = [str(s.get("title") or "") for s in holding if s.get("title")]
    if "deployed" in found and any(
        s.get("merged_at") and s.get("live") is True and not s.get("deployed_at")
        for s in sessions
    ):
        found.pop("deployed")
    proof = [found[k] for k in kinds if k in found]
    missing = [k for k in kinds if k not in found]
    if not kinds:
        state = "not_provable"
        missing = []
    elif failed is not None and failed["at"] >= float(
        (found.get("checked_live") or {}).get("at") or 0.0
    ):
        state = "false"
        if "checked_live" not in missing and "checked_live" in kinds:
            missing.append("checked_live")
        proof = [p for p in proof if p["kind"] != "checked_live"]
    elif (
        "checked_live" in found
        and deployed_at
        and deployed_at > found["checked_live"]["at"]
    ):
        state = "unchecked_since_deploy"
    elif not missing:
        state = "true"
    else:
        state = "open"
    out = {
        "id": sid,
        "n": n,
        "text": str(stmt.get("text") or ""),
        "state": state,
        "proof": proof,
        "missing": missing,
        "proof_kinds": asked,
        "sessions": [str(s.get("lineage_id") or "") for s in sessions],
        "agreed": bool(agreed),
    }
    if notes:
        out["notes"] = notes
    if waits_on and "merged" in missing:
        out["waits_on"] = waits_on[:5]
    if state == "false" and failed is not None:
        words = str(
            failed["check"].get("detail") or failed["check"].get("evidence") or ""
        ).strip()
        out["failed"] = fact(
            "check_failed",
            "The live check failed" + (": " + words[:200] if words else ""),
            failed["at"],
            now,
            failed["sess"],
        )
    if state == "unchecked_since_deploy":
        out["unchecked_since"] = float(deployed_at)
    return out


def count(statements: List[dict], agreed: bool) -> dict:
    return {
        "true": sum(1 for s in statements if s.get("state") == "true"),
        "of": len(statements),
        "proposed": not agreed,
    }


# --------------------------------------------------------------------------- #
# The state word (§3)
# --------------------------------------------------------------------------- #
def _oldest_card(facts: List[dict]) -> Optional[Tuple[dict, dict]]:
    best = None
    for s in facts:
        card = s.get("card")
        if isinstance(card, dict) and card.get("id"):
            if best is None or float(card.get("at") or 0) < float(
                best[0].get("at") or 0
            ):
                best = (card, s)
    return best


def _first_wait(facts: List[dict]) -> Optional[Tuple[dict, dict]]:
    best = None
    for s in facts:
        for w in s.get("waiting_on") or []:
            if isinstance(w, dict) and w.get("who"):
                if best is None or float(w.get("since") or 0) < float(
                    best[0].get("since") or 0
                ):
                    best = (w, s)
    return best


def project_state(
    statements: List[dict],
    agreed: bool,
    facts: List[dict],
    now: float,
    had_work: Optional[bool] = None,
    agreed_at: float = 0.0,
) -> dict:
    """The State shape: ``{word, since, whose_move, fact, why}`` where
    ``why`` names the case for the words module (label and reason are
    worded by ``projects_words.state_words``). ``had_work``: whether any
    session was ever on it (closed ones count; default: any fact).
    ``agreed_at``: when the finish line was agreed (0: unknown)."""
    total = len(statements)
    all_true = total > 0 and all(s.get("state") == "true" for s in statements)
    if all_true and agreed:
        last = max(
            (p["at"] for s in statements for p in s.get("proof") or []), default=0.0
        )
        return {
            "word": "done",
            "since": last,
            "whose_move": {"who": None},
            "why": "done",
            "fact": fact("done", "Every point is true", last, now),
        }
    card = _oldest_card(facts)
    if card is not None:
        c, sess = card
        at = float(c.get("at") or 0.0)
        opens = {"hash": str(c.get("hash") or "")} if c.get("hash") else None
        return {
            "word": "you",
            "since": at,
            "whose_move": {"who": "you", "card": str(c["id"]), "asked_at": at},
            "why": "card",
            "card": c,
            "fact": fact("card", str(c.get("text") or ""), at, now, sess, opens),
        }
    if all_true and not agreed:
        last = max(
            (p["at"] for s in statements for p in s.get("proof") or []), default=0.0
        )
        return {
            "word": "you",
            "since": last,
            "whose_move": {"who": "you", "card": None, "asked_at": last},
            "why": "agree",
            "fact": fact("agree", "The finish line is not agreed yet", last, now),
        }
    wait = _first_wait(facts)
    if wait is not None:
        w, sess = wait
        since = float(w.get("since") or 0.0)
        return {
            "word": "other",
            "since": since,
            "whose_move": {
                "who": str(w["who"]),
                "since": since,
                "last_asked_at": float(w.get("last_asked_at") or since),
            },
            "why": "other",
            "wait": w,
            "fact": fact("waiting", str(w.get("what") or ""), since, now, sess),
        }
    working = [s for s in facts if s.get("working")]
    if working:
        s = working[0]
        at = float(s.get("touched_at") or 0.0)
        return {
            "word": "track",
            "since": at,
            "whose_move": {"who": None},
            "why": "working",
            "working": working,
            "fact": fact("working", "Working", at, now, s),
        }
    waiting = [
        s
        for s in facts
        if s.get("deploy_until")
        and float(s["deploy_until"]) > now
        and not s.get("deployed_at")
    ]
    if waiting:
        s = waiting[0]
        return {
            "word": "track",
            "since": float(s.get("merged_at") or 0.0),
            "whose_move": {"who": None},
            "why": "deploy_wait",
            "fact": fact(
                "deploy_wait",
                "Waiting for the deploy",
                float(s.get("merged_at") or 0.0),
                now,
                s,
            ),
        }
    touched = max((float(s.get("touched_at") or 0) for s in facts), default=0.0)
    late = [
        s
        for s in facts
        if s.get("deploy_until")
        and float(s["deploy_until"]) <= now
        and not s.get("deployed_at")
    ]
    if not late and (not agreed or not total):
        # Nobody is stuck: nobody has said what done means yet. The person's
        # move is to say it (agreeing to the proposal when there is one).
        text = (
            "A finish line is proposed, not agreed"
            if total
            else "Nobody has said what done looks like"
        )
        return {
            "word": "no_finish",
            "since": 0.0,
            "whose_move": {
                "who": "you",
                "card": None,
                "move": "finish_line",
                "proposed": total,
            },
            "why": "proposed" if total else "no_finish",
            "fact": fact("finish_line", text, 0.0, now),
        }
    if not late and not (bool(facts) if had_work is None else had_work):
        # Agreed, but no session was ever on it: work never went, so it
        # cannot have stopped. The person's move is to start it.
        return {
            "word": "you",
            "since": 0.0,
            "whose_move": {
                "who": "you",
                "card": None,
                "move": "start",
                "asked_at": 0.0,
            },
            "why": "start",
            "fact": fact("start", "No session is on it yet", 0.0, now),
        }
    ship = [s for s in facts if s.get("unshipped")]
    if ship and not late and agreed and total:
        # Agreed, nothing working, and a session's work sits unmerged (done
        # before the finish line was agreed, in the desktop walk): what is
        # left is to ship it, not to send a session on it.
        s = max(ship, key=lambda x: float(x.get("touched_at") or 0.0))
        since = max(agreed_at, float(s.get("touched_at") or 0.0))
        return {
            "word": "you",
            "since": since,
            "whose_move": {
                "who": "you",
                "card": None,
                "move": "ship",
                "asked_at": since,
            },
            "why": "ship",
            "ship": s,
            "fact": fact("ship", "Its work is not merged yet", since, now, s),
        }
    if facts and not late and agreed_at and touched <= agreed_at:
        # Agreed, and no open session has done anything since: agreeing tells
        # no session to start, so nothing went and stopped. The person's move
        # is to send one on it (a project once read red "Stuck" the moment
        # its finish line was agreed). Closed sessions leave no fact to say
        # when they last worked, so with none open it stays Stuck.
        return {
            "word": "you",
            "since": agreed_at,
            "whose_move": {
                "who": "you",
                "card": None,
                "move": "send",
                "asked_at": agreed_at,
            },
            "why": "agreed",
            "fact": fact(
                "agreed", "Nothing has moved since it was agreed", agreed_at, now
            ),
        }
    # Work was going and stopped, with no move a person can name: Stuck.
    why = "late_deploy" if late else "nobody"
    src = late[0] if late else None
    return {
        "word": "stuck",
        "since": touched,
        "whose_move": {"who": None},
        "why": why,
        "late": src,
        "fact": fact("stuck", "Nobody's move", touched, now, src),
    }


def sort_key(state: dict, touched_at: float = 0.0) -> tuple:
    """Stuck first, then Waiting on you oldest first, then someone else, on
    track, done."""
    word = state.get("word") or "stuck"
    rank = WORDS.index(word) if word in WORDS else 0
    since = float(state.get("since") or 0.0)
    if word in ("you", "other"):
        return (rank, since)
    return (rank, -float(touched_at or 0.0))


def closest_to_done(lines: List[dict]) -> Optional[dict]:
    """§9 a session in two projects: its card carries the project whose
    statement is closest to done (most of its points true, then fewest
    points left)."""
    best = None
    best_key = None
    for line in lines:
        c = line.get("_count") or {}
        of = int(c.get("of") or 0)
        true = int(c.get("true") or 0)
        key = ((true / of) if of else -1.0, -(of - true), line.get("name") or "")
        if best_key is None or key > best_key:
            best, best_key = line, key
    return best


# --------------------------------------------------------------------------- #
# When it will be done (the estimate)
# --------------------------------------------------------------------------- #
#: Nothing met, nothing working, no card for this long: the pace of the past
#: says nothing about the future, so there is no estimate, only the stall.
STALL_S = 7 * 86400.0
#: The smallest stretch of work a pace is taken from (one point met in a
#: minute would promise the rest in minutes).
MIN_WORK_S = 3600.0


def _met_at(stmt: dict) -> float:
    """When a true statement became true: its newest proof."""
    return max(
        (float(p.get("at") or 0.0) for p in stmt.get("proof") or []), default=0.0
    )


def estimate(
    statements: List[dict],
    agreed: bool,
    facts: List[dict],
    start_at: float,
    now: float,
) -> dict:
    """How long until every point is met, from the pace so far (design
    "Projects in one look": state + finish line, what is in the way, who is
    waiting, when it will be done). Pure.

    ``{kind, met, of, proposed, spent_s, work_s, left_s, quiet_s,
    yours: {points, since, waited_s}, unprovable: [n]}`` where ``kind`` is

    * ``no_finish``: no statement, nothing to measure against;
    * ``no_point``: none met yet, so there is no pace;
    * ``done``: every point met (``spent_s`` from the start to the last);
    * ``stalled``: some met, but nothing met, worked on or asked for
      :data:`STALL_S` (``quiet_s``): the old pace would be a guess;
    * ``days``: ``left_s`` = the points left × the time each met point took.

    The time a card has waited on the person is theirs, not the agents': it
    is left out of the pace (``work_s`` = time since the start minus
    ``yours.waited_s``), and ``yours.points`` counts the open points whose
    sessions wait on a card, so the words can say "after you answer"."""
    of = len(statements)
    met = [s for s in statements if s.get("state") == "true"]
    last_met = max((_met_at(s) for s in met), default=0.0)
    starts = [float(start_at or 0.0)] if start_at else []
    starts += [_met_at(s) for s in met if _met_at(s)]
    start = min(starts) if starts else now
    start = min(start, now)
    spent = max(0.0, now - start)
    carded = {
        str(f.get("lineage_id") or "")
        for f in facts
        if isinstance(f.get("card"), dict) and f["card"].get("id")
    }
    open_ = [s for s in statements if s.get("state") != "true"]
    your_points = sum(
        1 for s in open_ if carded & {str(x) for x in s.get("sessions") or []}
    )
    if carded and open_ and not your_points:
        your_points = 1  # a card on the project's work holds its next point
    since = min(
        (
            float(f["card"].get("at") or now)
            for f in facts
            if str(f.get("lineage_id") or "") in carded
        ),
        default=0.0,
    )
    waited = min(spent, max(0.0, now - since)) if carded and open_ else 0.0
    out = {
        "kind": "days",
        "met": len(met),
        "of": of,
        "proposed": not agreed,
        "spent_s": spent,
        "work_s": max(0.0, spent - waited),
        "left_s": 0.0,
        "quiet_s": 0.0,
        "yours": {
            "points": your_points if carded and open_ else 0,
            "since": since if carded and open_ else 0.0,
            "waited_s": waited,
        },
        "unprovable": [
            int(s.get("n") or 0) for s in open_ if s.get("state") == "not_provable"
        ],
    }
    if not of:
        out["kind"] = "no_finish"
        return out
    if len(met) == of:
        out["kind"] = "done"
        out["spent_s"] = max(0.0, last_met - start)
        return out
    if not met:
        out["kind"] = "no_point"
        return out
    moved = max([last_met, start] + [float(f.get("touched_at") or 0.0) for f in facts])
    quiet = max(0.0, now - moved)
    if quiet >= STALL_S and not carded and not any(f.get("working") for f in facts):
        out["kind"] = "stalled"
        out["quiet_s"] = quiet
        return out
    per_point = max(out["work_s"], MIN_WORK_S) / len(met)
    out["left_s"] = per_point * (of - len(met))
    return out
