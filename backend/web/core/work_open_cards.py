"""The two Needs you cards of open work (wave 1.28, ``core.work_open``).

Built from the store on every ``GET /api/decisions`` (``core.decisions``
takes them in with its other cards that hang on no session row, through
``cards_in``), in ``core.decisions``' card contract:

* ``live_check`` (band ``to_check``): a live check that needs the person: a
  step only they can do, a step with no evidence, doubt, or a check that
  could not run (said plainly: "No live check ran: ..."). It shows what the
  agent saw (``look_at`` and the ``evidence`` fold). Yes "It works" ends the
  work (``POST /api/work-open/{id}/works``); No "Something's wrong..." needs
  a note and gives it to the session, reopening it when it was closed
  (``POST /api/work-open/{id}/wrong``).
* ``project_production`` (band ``yours``: MindFlock's own question, no
  session, blocking nobody, so after every other card): asked once per
  project, after its first merge: "Where does <project> run once it's
  merged?". Yes "It runs here..." is a ``VIEW`` call (the client opens its
  form, ``view``: ``project-production``, ``slug``: the project) that ends in
  ``PUT /api/projects/production``; No "Nothing to deploy" and the extra
  "Not now" answer it from the card (kind ``nothing`` / ``later``).

The same ``live_check`` card also says "No live check ran" (Yes "Try
again"), "The deploy hasn't shown up" / "The live check hasn't answered"
(Yes "Check now", No "Something's wrong...", extra "Keep waiting"), and a
pull request closed without merging (Yes "Set it aside").

A card leaves when its source stops asking: the work moved on, the project
was answered. :func:`without_held_verify` drops the Verify card of a
checklist a live check speaks for, this round's or an earlier one's, so it
does not show beside it or after it (``core.decisions``).
"""

from __future__ import annotations

import time
from typing import List, Optional

from backend.web.core import work_open as _wo

KIND_LIVE = "live_check"
KIND_PROJECT = "project_production"
GLYPH_LIVE = "k-review"
GLYPH_PROJECT = "k-question"
#: The cases of :func:`work_open.decide` that are a card.
CARD_CODES = (
    "ask",
    "no_check",
    "late_deploy",
    "late_check",
    "pr_closed",
    "check_failed",
    "deploy_failed",
    "note_stuck",
    "no_fix",
)
#: The row's few words while a ``live_check`` card is its session's card.
LINE_WORDS = {
    "check_failed": "Live check failed",
    "deploy_failed": "Deploy failed",
    "note_stuck": "Couldn't give your note",
    "no_fix": "Answered without a fix",
    "ask": "Does it work live?",
    "no_check": "No live check ran",
    "late_deploy": "The deploy is late",
    "late_check": "The live check is late",
    "pr_closed": "PR closed, not merged",
}
#: Session cards that say "check this work before it goes": not for work
#: already merged (its new commits are a new round, which brings them back).
PRE_MERGE_KINDS = ("review", "ready_for_pr")


def _session(item: dict) -> Optional[dict]:
    if not item.get("session_open") or not item.get("title"):
        return None
    return {
        "title": item["title"],
        "lineage_id": item["id"],
        "agent": "",
        "agent_logo": "",
        "device": item.get("device") or "",
    }


def live_card(item: dict, now: float, decided: Optional[dict] = None) -> dict:
    """The ``live_check`` card for work that needs the person: the check
    needs them (Yes "It works", No "Something's wrong..."), no check could
    run (Yes "Try again"), or the deploy or the check is late (Yes "Check
    now", extra "Keep waiting"). A closed pull request asks to set it aside."""
    from backend.web.core import decisions as _d

    decided = decided or {}
    code = str(decided.get("code") or "")
    check = item.get("check") or {}
    deploy = item.get("deploy") or {}
    title = item.get("title") or "This work"
    base = "/api/work-open/%s" % _d._enc(item["id"])
    evidence = str(check.get("evidence") or "").strip()
    detail = str(check.get("detail") or "").strip()
    no = _d._no(
        "Something's wrong...",
        "Gives your note to %s%s"
        % (title, "" if item.get("session_open") else ", reopening it"),
        note=True,
    )
    acts = {
        "yes": [_d._post(base + "/works")],
        "no": [_d._post(base + "/wrong", {"note": _d.NOTE}, if_note=True)],
    }
    extras: List[dict] = []
    works = False
    yes = _d._yes("It works", "Marks it done: checked live, it works")
    headline = "Does %s work live?" % title
    look = detail or "The live check needs you to say."
    seen = evidence or detail or "The agent left no notes."
    since = _wo._f(check.get("at")) or _wo._f(item.get("since")) or now
    if code == "no_check":
        headline = "No live check ran for %s" % title
        look = detail or "The live check could not start."
        yes = _d._yes("Try again", "Starts the live check again")
        acts["yes"] = [_d._post(base + "/check_now")]
        extras.append({"label": "It works", "op": "works"})
        acts["works"] = [_d._post(base + "/works")]
    elif code in ("late_deploy", "late_check"):
        late_deploy = code == "late_deploy"
        headline = (
            "The deploy of %s hasn't shown up" % title
            if late_deploy
            else "The live check of %s hasn't answered" % title
        )
        look = str(decided.get("why") or "")
        seen = str(deploy.get("why") or "") if late_deploy else (evidence or detail)
        seen = seen or "Nothing has come back yet."
        since = (
            _wo._f(deploy.get("patience_until")) or _wo._f(item.get("merged_at"))
            if late_deploy
            else _wo._f(check.get("started_at"))
        ) or now
        yes = _d._yes("Check now", "Starts the live check now")
        acts["yes"] = [_d._post(base + "/check_now")]
        extras.append({"label": "Keep waiting", "op": "keep_waiting"})
        acts["keep_waiting"] = [_d._post(base + "/keep_waiting")]
    elif code in ("check_failed", "deploy_failed"):
        failed_deploy = code == "deploy_failed"
        headline = (
            "%s's deploy failed" % title
            if failed_deploy
            else "%s doesn't work live" % title
        )
        look = str(decided.get("line") or "")
        seen = _wo._saw(item) or "The check left no notes."
        since = _wo._f(check.get("at")) or _wo._f(item.get("since")) or now
        yes = dict(
            _d._yes("Send it back", "Gives %s what the check saw, to fix it" % title),
            note_optional=True,
        )
        acts["yes"] = [_d._post(base + "/send_back", {"note": _d.NOTE})]
        no, works = None, True
        extras.append({"label": "Check again", "op": "check_now"})
        acts["check_now"] = [_d._post(base + "/check_now")]
    elif code == "note_stuck":
        answer = item.get("answer") or {}
        headline = "Couldn't give your note to %s" % title
        look = str(decided.get("why") or "")
        seen = str(answer.get("note") or answer.get("saw") or "") or "No note kept."
        since = _wo._f(answer.get("at")) or now
        if _wo.repo_gone(item):
            # Nowhere to give it (judge 10, newcomer 9): Try again could
            # only fail again.
            look = look or (
                "Its session can't be reopened, and its repository is not on "
                "this computer any more"
            )
            yes = _d._yes("Set it aside", "Ends it without a live check")
            acts["yes"] = [_d._post(base + "/set_aside")]
        else:
            yes = _d._yes("Try again", "Tries to give %s your note again" % title)
            acts["yes"] = [_d._post(base + "/resend")]
        no, works = None, True
    elif code == "no_fix":
        answer = item.get("answer") or {}
        headline = str(decided.get("line") or "%s answered without a fix" % title)
        look = str(decided.get("why") or "")
        seen = str(answer.get("note") or answer.get("saw") or "") or "No note kept."
        since = _wo._f(answer.get("finished_at")) or _wo._f(answer.get("at")) or now
        yes = dict(
            _d._yes("Send it back", "Gives %s your note again, to fix it" % title),
            note_optional=True,
        )
        acts["yes"] = [_d._post(base + "/send_back", {"note": _d.NOTE})]
        no, works = None, True
    elif code == "pr_closed":
        headline = "The pull request of %s closed without merging" % title
        look = "Set it aside, or open its session to send it again."
        seen = str(item.get("pr_url") or "") or "No address kept."
        since = _wo._f(item.get("pr_closed_at")) or now
        yes = _d._yes("Set it aside", "Ends it without a live check")
        acts["yes"] = [_d._post(base + "/set_aside")]
        no = _d._no("Keep it", "Leaves it in open work; this card goes")
        acts["no"] = [_d._local("dismiss")]
    if works:
        # "It works" overrides what went wrong: a quiet answer of its own,
        # never the No, which every card draws with a cross (judge 10,
        # newcomer 9: "It works" drawn with an ✕).
        acts.pop("no", None)
        extras.insert(0, {"label": "It works", "op": "works"})
        acts["works"] = [_d._post(base + "/works")]
    if code != "pr_closed" and acts["yes"][0]["path"] != base + "/set_aside":
        extras.append({"label": "Set it aside", "op": "set_aside"})
        acts["set_aside"] = [_d._post(base + "/set_aside")]
    failed = code in ("check_failed", "deploy_failed", "note_stuck")
    return {
        # The moment is in the id: a new question is a new card.
        "id": _d._card_id(KIND_LIVE, "%s:%s:%s" % (item["id"], code, since)),
        "kind": KIND_LIVE,
        "glyph": GLYPH_LIVE,
        "band": "trouble" if code in ("check_failed", "deploy_failed") else "to_check",
        # What its session's row, the list and the phone say while this is
        # its card (``decisions.session_line``): "Live check failed", never
        # the row's own "Verify failed" (judge 10, daily 1).
        "line": _d.session_line(
            "failed" if failed else "review", LINE_WORDS.get(code, "Check it live")
        ),
        "session": _session(item),
        "subject": title,
        "since": since,
        "age_text": _d.age_text(since, now),
        "headline": headline,
        "look_at": {"text": look},
        "folds": [{"id": "evidence", "title": "What the agent saw", "body": seen}],
        "yes": yes,
        "no": no,
        "extras": extras,
        "work": {"id": item["id"], "project": item.get("project") or ""},
        "_acts": acts,
    }


def project_card(ask: dict, since: float, now: float) -> dict:
    from backend.web.core import decisions as _d

    slug, project = ask["slug"], ask.get("project") or ask["slug"]
    path = "/api/projects/production"
    return {
        "id": _d._card_id(KIND_PROJECT, "%s:%d" % (slug, int(ask.get("times") or 0))),
        "kind": KIND_PROJECT,
        "glyph": GLYPH_PROJECT,
        # It blocks nobody: after every waiting, failed and to-check card,
        # and never counted as waiting.
        "band": "yours",
        "session": None,
        "subject": project,
        "since": since,
        "age_text": _d.age_text(since, now),
        "headline": "Where does %s run once it's merged?" % project,
        "look_at": {
            "text": "Say where it runs and MindFlock checks each merge there "
            "once it is deployed."
        },
        "folds": [],
        "yes": _d._yes("It runs here...", "Opens the form to say where it runs"),
        "no": _d._no("Nothing to deploy", "Merged is done for %s" % project),
        "extras": [{"label": "Not now", "op": "later"}],
        "project": dict(
            {"slug": slug, "project": project},
            **({"suggest": ask["suggest"]} if ask.get("suggest") else {}),
        ),
        "_acts": {
            "yes": [
                {
                    "method": "VIEW",
                    "path": "project-production",
                    "json": {"slug": slug},
                    "if_note": False,
                }
            ],
            "no": [
                {
                    "method": "PUT",
                    "path": path,
                    "json": {"slug": slug, "kind": "nothing"},
                    "if_note": False,
                }
            ],
            "later": [
                {
                    "method": "PUT",
                    "path": path,
                    "json": {"slug": slug, "kind": "later"},
                    "if_note": False,
                }
            ],
        },
    }


def cards(now: Optional[float] = None, rows: Optional[List[dict]] = None) -> List[dict]:
    """Every open-work card, from the store. Never raises (an unreadable
    store has no cards).

    Each item is decided as ``GET /api/work-open`` decides it: with its
    session's row (``rows``, default the published rows), so the list and
    the cards never disagree on whether it waits for the person (judge 10,
    daily 1: work sent back read "you" in the list, with no card)."""
    now = time.time() if now is None else now
    try:
        data = _wo.read()
        settings = _wo._verify_settings()
    except Exception:  # noqa: BLE001
        return []
    try:
        by_lid = _wo._rows_by_lineage(_wo._snapshot_rows() if rows is None else rows)
    except Exception:  # noqa: BLE001
        by_lid = {}
    out: List[dict] = []
    first_merge: dict = {}
    items = data.get("items") or {}
    for item in items.values():
        try:
            if item.get("remote") or not _wo.visible(item, items):
                continue
            slug = item.get("slug") or ""
            merged = _wo._f(item.get("merged_at"))
            if merged:
                first_merge[slug] = min(first_merge.get(slug, merged), merged)
            if item.get("frozen") or _wo._f(item.get("set_aside_at")):
                continue
            # Sent back: no card while it is on its way or being fixed
            # (``decide`` says building); one when it can't go, or came back
            # without a fix.
            row = by_lid.get(item["id"]) or by_lid.get(
                str(item.get("carried_lid") or "")
            )
            prod = _wo.production_with_usual(slug, data, settings)
            d = _wo.decide(item, prod, row, now)
            if d["stage"] in ("you", "failed") and d.get("code") in CARD_CODES:
                out.append(live_card(item, now, d))
        except Exception:  # noqa: BLE001 — one item never hides the rest
            continue
    for ask in _wo.ask_projects(data, settings, now):
        out.append(project_card(ask, first_merge.get(ask["slug"], now), now))
    return out


def _held_items() -> List[dict]:
    try:
        items = _wo.all_items()
    except Exception:  # noqa: BLE001
        return []
    return [i for i in items if not i.get("remote") and not i.get("frozen")]


def without_held_verify(cards_out: List[dict]) -> List[dict]:
    """``cards_out`` without the Verify card of a checklist open work's live
    check uses (:func:`work_open.is_held_verify`: this round's, or an earlier
    round's result from before the new round began): one card for the work,
    the ``live_check`` one, or none once it was sent back."""
    items = _held_items()
    if not items:
        return cards_out
    kept = []
    for c in cards_out:
        key = str(c.get("_key") or "")
        if c.get("kind") == "verify" and key.startswith("verify:"):
            # verify:<plan>@<at>:<state>
            plan, _sep, rest = key[len("verify:") :].rpartition("@")
            at = _wo._f(rest.split(":", 1)[0])
            if any(_wo.is_held_verify(i, plan, at) for i in items):
                continue
        kept.append(c)
    return kept


def merged_titles() -> tuple:
    """The sessions (by title and by lineage) whose work is merged and not
    yet a new round: their review and ready-for-PR cards are over."""
    try:
        items = _wo.all_items()
    except Exception:  # noqa: BLE001
        return set(), set()
    titles, lineages = set(), set()
    for item in items:
        if item.get("remote") or item.get("frozen"):
            continue
        if not _wo._f(item.get("merged_at")):
            continue
        if item.get("title"):
            titles.add(str(item["title"]))
        lineages.add(str(item.get("id") or ""))
    return titles, lineages


def one_card_per_work(cards_out: List[dict]) -> List[dict]:
    """``cards_out`` with one card per piece of work: no Verify card for a
    checklist the live check speaks for (:func:`without_held_verify`), and no
    review or ready-for-PR card for work already merged (its live check, or
    nothing, speaks for it)."""
    cards_out = without_held_verify(cards_out)
    titles, lineages = merged_titles()
    if not titles and not lineages:
        return cards_out
    kept = []
    for c in cards_out:
        if c.get("kind") in PRE_MERGE_KINDS:
            sess = c.get("session") or {}
            if sess.get("device"):
                kept.append(c)
                continue
            if (
                str(sess.get("lineage_id") or "") in lineages
                or str(sess.get("title") or "") in titles
            ):
                continue
        kept.append(c)
    return kept
