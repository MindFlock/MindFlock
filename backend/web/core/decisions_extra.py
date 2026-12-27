"""The rest of what waits on the person, as decision cards (SPEC §6.2, §6.4).

:mod:`backend.web.core.decisions` builds the cards for the asks, the routes,
the reviews and the agents that closed; this module builds the others, on the
same contract, with the same helpers and the same word table (``BUTTON_WORDS``
there — there is no second one):

* **Follow-up due** (``followup``, To check): a follow-up whose check came
  back, or whose time came for the person to check it. *It worked* closes it;
  *Didn't work…* closes it as not working and its session gets the why.
* **Approval from Your list** (``approval``, From your list): a to-do whose
  one action waits for Approve. *Approve: …* starts it; *Not needed…* checks
  it off with the person's why; *I'll do it myself* leaves it theirs. A to-do
  whose own check came back to the person is a card too. A plain to-do of the
  person's own, or a note, is never a card: nothing is stopped on it (it
  stays on Your list).
* **Verify** (``verify``): the session's own Verify waiting on a person, or
  failed; and a **standalone Verify** — a checklist no live session's row
  carries (the work shipped, or its session closed) that waits on the person
  or failed.
* **Plan** (``plan``, Waiting on you): a Plan-first session that wrote its
  plan and waits for Go (the row's ``redzone.plan_pending``). *Sounds good*
  is Go, only the planned files.
* **Scheduled run failed or did not start** (``scheduled_failure``, Stopped
  or failing): *Try again* starts it now; *Leave it* takes it off the list —
  the same item Incoming › Scheduled shows, so deciding it there clears the
  card and deciding the card clears it there.
* **Checks failed** (``checks``, Stopped or failing): the worktree's check
  command failed on the current commit (pushing waits on it), or its
  pre-commit hook stopped a commit.

Not cards, on purpose: an agent at its usage limit waits and carries on by
itself at the reset (a muted state on its row, SPEC §4.3); the account and
memory asks (Ask me mode, SPEC §13) become cards when their rows exist.

PURE: every builder turns rows into cards; :func:`backend.web.core.decisions.
decisions` gathers the inputs.
"""

from __future__ import annotations

import re
from typing import Callable, Dict, Iterable, List, Optional

from backend.web.core import decisions as D

__all__ = [
    "ONE_WORDING",
    "WAITING_BUILDERS",
    "checks_card",
    "followup_card",
    "plan_card",
    "row_cards",
    "scheduled_failure_card",
    "standalone_verify_cards",
    "todo_card",
    "verify_card",
]

#: The kinds of this module that keep one wording in every set (SPEC §6.2's
#: full table, Friendly column) — the same words as the web UI's
#: ``ONE_WORDING`` (frontend/src/lib/buttonWords.ts; pinned by
#: tests/unit/test_decisions_extra.py).
ONE_WORDING = {
    "verify": {"yes": "Verified", "no": "Not verified…"},
    "approval": {"no": "Not needed…"},
    "followup": {"yes": "It worked", "no": "Didn't work…"},
}
#: The extras' words (one wording in every set).
VERIFY_AGAIN = "Verify again"
OPEN_SESSION = "Open session"
LEAVE_IT = "Leave it"
PLEASE_FIX = "Please fix it"

#: The views an extra can open in the client (``{"method": "VIEW"}``; the
#: decisions route answers ``{ok, view, session?}`` and does nothing else).
VIEW_SCHEDULED = "scheduled"
VIEW_YOUR_LIST = "your-list"
VIEW_MAP = "map"


def _view(view: str, title: str = "") -> dict:
    """Nothing on the server: the client opens ``view`` (with ``title``'s
    session, when one is named)."""
    return {
        "method": "VIEW",
        "path": view,
        "json": {"session": title} if title else {},
        "if_note": False,
    }


def _plural(n: int, word: str) -> str:
    return "%d %s" % (n, word if n == 1 else word + "s")


# --------------------------------------------------------------------------- #
# Scheduled run failed, or did not start
# --------------------------------------------------------------------------- #
def fix_in_words(fix: str, yes: str) -> str:
    """A run's fix with its "Run it again" said as the button drawn (``yes``),
    or, with none, where to run it from (judge 3, D12: the fix named a
    button the card didn't have). The web's lib/decisions ``fixInWords``."""
    return re.sub(
        r"\bRun it again\b",
        lambda _m: yes or "run it again from Incoming › Scheduled",
        fix,
        count=1,
    )


def scheduled_failure_card(ctx: "D._Ctx", w: dict) -> dict:
    """A run that started by itself and failed, or never started (an outbox
    ``unattended`` row). Its two answers go to the item's own endpoints, the
    ones Incoming › Scheduled uses, so one answer clears it everywhere."""
    u = w.get("unattended") if isinstance(w.get("unattended"), dict) else {}
    ukey = str(u.get("key") or "")
    title = str(w.get("title") or "")
    reason = u.get("reason") if isinstance(u.get("reason"), dict) else {}
    upath = "/api/unattended/%s" % D._enc(ukey)
    acts: Dict[str, List[dict]] = {
        "no": [D._post(upath + "/dismiss")],
        "scheduled": [_view(VIEW_SCHEDULED)],
    }
    yes_w, no_w = D._words("scheduled_failure", ctx.words)
    actions = list(w.get("actions") or [])
    yes = None
    if "run_now" in actions:
        acts["yes"] = [D._post(upath + "/run")]
        yes = D._yes(
            yes_w,
            (
                "Starts its route again now"
                if u.get("kind") == "flight"
                else "Starts it now in a new session"
            ),
        )
    extras = [{"label": "Open in Incoming › Scheduled", "op": "scheduled"}]
    live = bool(title) and title in ctx.by_title
    if live:
        acts["open"] = [D._open(title)]
        extras.append({"label": OPEN_SESSION, "op": "open"})
    fix = fix_in_words(
        str(reason.get("fix") or ""),
        yes["label"] if yes else "",
    )
    name = str(u.get("name") or "")
    # The headline says which run it was: the reason when it names the run
    # ("The nightly docs sweep did not start: …"), else the run's own line
    # ("Scheduled run of “weekly-digest” didn't succeed", core.unattended
    # title_line) with the reason under it (judge 3, D12).
    why = str(reason.get("text") or "")
    named = not name or name.lower() in why.lower()
    head = why if (why and named) else ""
    if head:
        why = ""
    return D._card(
        ctx,
        "scheduled_failure",
        "unattended:%s" % ukey,
        title if live else "",
        D._num(reason.get("at")) or D._num(w.get("since")),
        D._first(
            head,
            w.get("text"),
            name and "The scheduled run “%s” did not start" % name,
            reason.get("text"),
            "A scheduled run did not start",
        ),
        "trouble",
        yes=yes,
        no=D._no(no_w, "Off the list"),
        acts=acts,
        look_at=(
            {"text": " — ".join(x for x in (why, fix) if x)} if (why or fix) else None
        ),
        folds=[
            D._details(
                ctx.by_title.get(title),
                [("Run", name), ("Computer", u.get("device") or "")],
            )
        ],
        extras=extras,
        subject=(title if live else ("“%s”" % name if name else (title or "this run"))),
    )


# --------------------------------------------------------------------------- #
# From Your list
# --------------------------------------------------------------------------- #
def todo_card(ctx: "D._Ctx", w: dict) -> dict:
    """A to-do of Your list that waits on the person (an outbox ``todo``
    row): an approval, or one whose own check came back to them."""
    t = w.get("todo") if isinstance(w.get("todo"), dict) else {}
    tid = str(t.get("id") or "")
    what = str(t.get("what") or "")
    text = str(w.get("text") or "a to-do")
    ipath = "/api/todo/items/%s" % D._enc(tid)
    acts: Dict[str, List[dict]] = {"list": [_view(VIEW_YOUR_LIST)]}
    extras: List[dict] = []
    look = what if what and what != text else ""
    if t.get("why") == "approval":
        acts["yes"] = [
            {"method": "APPROVE", "path": tid, "json": {"what": what}, "if_note": False}
        ]
        acts["no"] = [_decline(ipath, close=True)]
        acts["mine"] = [_decline(ipath, close=False)]
        yes = D._yes(
            "Approve: %s" % D._one_line(what or text, 80),
            "An agent does it once and reports back",
            outward=True,
            careful=True,
        )
        no = D._no(ONE_WORDING["approval"]["no"], "Closes it with your why", note=True)
        extras.append({"label": "I'll do it myself", "op": "mine"})
        headline = D._first(text)
    else:
        acts["yes"] = [D._post(ipath + "/check")]
        yes = D._yes("Check again", "An agent checks it again and reports back")
        no = None
        # The to-do's own words say which one it is; why it is back is the
        # thing to look at (the same reason for every such to-do).
        headline = D._first(text, w.get("reason"))
        look = str(w.get("reason") or "")
    extras.append({"label": "Open Your list", "op": "list"})
    return D._card(
        ctx,
        "approval",
        "todo:%s@%s" % (tid, w.get("since") or ""),
        "",
        D._num(w.get("since")),
        headline,
        "yours",
        yes=yes,
        no=no,
        acts=acts,
        look_at={"text": look} if look else None,
        extras=extras,
        subject="Your list",
    )


def _decline(ipath: str, *, close: bool) -> dict:
    """``…/decline``: "Not needed" checks it off with the why; "I'll do it
    myself" leaves it the person's."""
    body = {"close": True, "note": D.NOTE} if close else {}
    return D._post(ipath + "/decline", body)


# --------------------------------------------------------------------------- #
# Follow-up due
# --------------------------------------------------------------------------- #
def followup_card(ctx: "D._Ctx", f: dict) -> dict:
    """A follow-up in ``needs_you``: its check came back, or its time came
    for the person to check it themselves (the ``due`` verdict)."""
    fid = str(f.get("id") or "")
    title = str(f.get("session") or "")
    live = title in ctx.by_title
    checks = [c for c in f.get("checks") or [] if isinstance(c, dict)]
    last = checks[-1] if checks else {}
    name = str(f.get("title") or "")
    fpath = "/api/followups/%s" % D._enc(fid)
    acts: Dict[str, List[dict]] = {
        "yes": [D._post(fpath + "/close", {"outcome": "worked"})],
        "no": [D._post(fpath + "/close", {"outcome": "didnt_work", "note": D.NOTE})]
        + (
            [
                D._send(
                    title,
                    "The follow-up “%s” did not work: %s" % (name, D.NOTE),
                )
            ]
            if live
            else []
        ),
        "later": [D._post(fpath + "/snooze", {"when": "tomorrow"})],
        "drop": [D._post(fpath + "/close", {"outcome": "dropped"})],
    }
    extras = [
        {"label": "Check again later", "op": "later"},
        {"label": "Drop", "op": "drop"},
    ]
    if live:
        acts["open"] = [D._open(title)]
        extras.append({"label": OPEN_SESSION, "op": "open"})
    question = str(f.get("question") or "")
    due = str(last.get("verdict") or "due") == "due"
    words = ONE_WORDING["followup"]
    return D._card(
        ctx,
        "followup",
        "followup:%s@%s" % (fid, last.get("at") or f.get("updated_at") or ""),
        title if live else "",
        D._num(last.get("at")) or D._num(f.get("updated_at")),
        D._first(
            (name and "Time to check: %s" % name) if due else "",
            last.get("summary"),
            question and "Did it work? %s" % question,
            name,
        ),
        "to_check",
        yes=D._yes(words["yes"], "Closes the follow-up"),
        no=D._no(
            words["no"],
            "Closes it as not working"
            + ("; its session gets your why" if live else ", with your why"),
            note=True,
        ),
        acts=acts,
        look_at={"text": question} if question else None,
        folds=[
            {
                "id": "details",
                "title": "Details",
                "body": "Follow-up: %s" % (name or fid),
            }
        ],
        extras=extras,
        subject=title if live else "“%s”" % (name or "a follow-up"),
    )


# --------------------------------------------------------------------------- #
# Verify: the session's own, and standalone
# --------------------------------------------------------------------------- #
def _steps_fold(steps: List[dict]) -> Optional[dict]:
    if not steps:
        return None
    return {
        "id": "how",
        "title": "How to check",
        "counts": str(len(steps)),
        "body": "\n".join(
            str(s.get("text") or "")
            + (" — " + str(s["expect"]) if s.get("expect") else "")
            for s in steps
        ),
    }


def _look_at_step(steps: List[dict]) -> Optional[dict]:
    first = steps[0] if steps else {}
    if not first.get("text"):
        return None
    text = str(first["text"])
    if first.get("expect"):
        text += " " + str(first["expect"])
    return {"text": text}


def _failed_reason(v: dict) -> str:
    failed = [s for s in v.get("failed_steps") or [] if isinstance(s, dict)]
    f0 = failed[0] if failed else {}
    return D._first(
        (
            (
                str(f0.get("text") or "")
                + (": " + str(f0["note"]) if f0.get("note") else "")
            )
            if f0
            else ""
        ),
        v.get("detail"),
    )


def verify_card(ctx: "D._Ctx", row: dict) -> Optional[dict]:
    """The session's own Verify waiting on a person, or failed (its row's
    ``verify``)."""
    v = row.get("verify") if isinstance(row.get("verify"), dict) else None
    if not v or not v.get("plan"):
        return None
    state = str(v.get("state") or "")
    if state not in ("needs_you", "failed", "blocked"):
        return None
    title = str(row.get("title") or "")
    plan = str(v["plan"])
    ppath = "/api/test-plans/%s" % D._enc(plan)
    acts: Dict[str, List[dict]] = {
        "open": [D._open(title)],
        "again": [D._post(ppath + "/run")],
    }
    extras = [
        {"label": VERIFY_AGAIN, "op": "again"},
        {"label": OPEN_SESSION, "op": "open"},
    ]
    since = D._num(v.get("at")) or D._num(row.get("activity_since"))
    key = "verify:%s@%s:%s" % (plan, v.get("at") or "", state)
    if state == "needs_you":
        steps = [s for s in v.get("human_steps") or [] if isinstance(s, dict)]
        acts["yes"] = [D._post(ppath + "/confirm", {"verified": True})]
        acts["no"] = [D._post(ppath + "/confirm", {"verified": False, "note": D.NOTE})]
        n = len(steps)
        return D._card(
            ctx,
            "verify",
            key,
            title,
            since,
            D._first(
                v.get("detail"),
                (
                    "Verify left %s only a person can try" % _plural(n, "step")
                    if n
                    else ""
                ),
                "Verify waits for you to confirm it works",
            ),
            "to_check",
            yes=D._yes(
                ONE_WORDING["verify"]["yes"],
                "Marks it verified: you tried it and it works",
            ),
            no=D._no(
                ONE_WORDING["verify"]["no"],
                "The agent gets what you saw and fixes it",
                note=True,
            ),
            acts=acts,
            look_at=_look_at_step(steps),
            folds=[_steps_fold(steps), D._details(row)],
            extras=extras,
        )
    acts["yes"] = [D._post(ppath + "/fix", {"in_session": True})]
    acts["no"] = [D._post(ppath + "/dismiss")]
    reason = _failed_reason(v)
    blocked = state == "blocked"
    return D._card(
        ctx,
        "verify",
        key,
        title,
        since,
        (
            ("Verify could not finish: %s" if blocked else "Verify failed: %s") % reason
            if reason
            else ("Verify could not finish" if blocked else "Verify failed")
        ),
        "trouble",
        yes=D._yes(
            PLEASE_FIX,
            "Its agent gets what failed, fixes it, then Verify runs again",
        ),
        no=D._no(LEAVE_IT, "Off the list"),
        acts=acts,
        look_at={"text": reason} if reason else None,
        folds=[D._details(row)],
        extras=extras,
    )


def _shipped(plan: dict) -> bool:
    """The work reached its live branch (or Verify is past that point)."""
    return bool(plan.get("live_at")) or plan.get("state") in (
        "due",
        "running",
        "done",
    )


def _plan_name(plan: dict) -> str:
    return str(plan.get("title") or plan.get("branch") or plan.get("id") or "")


def standalone_verify_cards(
    ctx: "D._Ctx",
    plans: Iterable[dict],
    rows: Iterable[dict],
    status: Optional[Callable[[dict, float], Optional[dict]]] = None,
) -> List[dict]:
    """A card per Verify checklist that waits on the person or failed and
    that no live session's row carries (its ``verify``): the work shipped and
    the check after the merge is the person's, or the session that walked it
    is still open but its row no longer shows it.

    ``status(plan, now)`` is the row pill's own rule
    (``test_plans.verify_status``); tests pass their own."""
    if status is None:
        from backend.web.core.test_plans import verify_status as status
    rows = [r for r in rows if isinstance(r, dict)]
    spoken = set()
    for r in rows:
        v = r.get("verify") if isinstance(r.get("verify"), dict) else None
        if v and v.get("plan"):
            spoken.add(str(v["plan"]))
    out: List[dict] = []
    for plan in plans or ():
        if not isinstance(plan, dict) or not plan.get("id"):
            continue
        pid = str(plan["id"])
        if pid in spoken or plan.get("state") in ("running", "generating"):
            continue
        runs = [r for r in plan.get("runs") or [] if isinstance(r, dict)]
        walker = str(runs[-1].get("session") or "") if runs else ""
        owner = next(
            (t for t in (pid, walker) if t and t in ctx.by_title),
            "",
        )
        if not _shipped(plan) and not owner:
            continue  # nobody left to answer it into (the Verify board keeps it)
        try:
            v = status(plan, ctx.now)
        except Exception:  # noqa: BLE001 — one odd plan never empties the list
            continue
        card = _standalone_card(ctx, plan, v, owner)
        if card is not None:
            out.append(card)
    return out


def _standalone_card(
    ctx: "D._Ctx", plan: dict, v: Optional[dict], owner: str
) -> Optional[dict]:
    pid = str(plan["id"])
    ppath = "/api/test-plans/%s" % D._enc(pid)
    name = _plan_name(plan)
    state = str((v or {}).get("state") or "")
    steps_all = [s for s in plan.get("steps") or [] if isinstance(s, dict)]
    acts: Dict[str, List[dict]] = {"again": [D._post(ppath + "/run")]}
    extras: List[dict] = []
    if owner:
        acts["open"] = [D._open(owner)]
        extras.append({"label": OPEN_SESSION, "op": "open"})
    details = D._details(
        ctx.by_title.get(owner),
        [("Checklist", name), ("Branch", "" if owner else plan.get("branch") or "")],
    )
    subject = owner or ("“%s”" % name if name else "a Verify")
    if state == "needs_you":
        steps = [s for s in v.get("human_steps") or [] if isinstance(s, dict)]
        acts["yes"] = [D._post(ppath + "/confirm", {"verified": True})]
        acts["no"] = [D._post(ppath + "/confirm", {"verified": False, "note": D.NOTE})]
        n = len(steps)
        return D._card(
            ctx,
            "verify",
            "verify:%s@%s:%s" % (pid, v.get("at") or "", state),
            owner,
            D._num(v.get("at")),
            D._first(
                n and "%s waits on you: %s to try" % (name, _plural(n, "step")),
                "%s waits for you to confirm it works" % name,
            ),
            "to_check",
            yes=D._yes(
                ONE_WORDING["verify"]["yes"],
                "Marks it verified: you tried it and it works",
            ),
            no=D._no(
                ONE_WORDING["verify"]["no"],
                (
                    "Marks it not verified; its session gets what you saw"
                    if owner
                    else "Marks it not verified, with what you saw"
                ),
                note=True,
            ),
            acts=acts,
            look_at=_look_at_step(steps),
            folds=[_steps_fold(steps), details],
            extras=[{"label": VERIFY_AGAIN, "op": "again"}] + extras,
            subject=subject,
        )
    if state in ("failed", "blocked"):
        # Verify runs again in the session that walked it, else a checker
        # walks the written steps: with neither, there is nothing to run.
        can_run = bool(owner or steps_all)
        if can_run:
            acts["yes"] = acts["again"]
        else:
            acts.pop("again")
        acts["no"] = [D._post(ppath + "/dismiss")]
        reason = _failed_reason(v)
        word = "could not finish" if state == "blocked" else "failed"
        return D._card(
            ctx,
            "verify",
            "verify:%s@%s:%s" % (pid, v.get("at") or "", state),
            owner,
            D._num(v.get("at")),
            (
                "Verify of %s %s: %s" % (name, word, reason)
                if reason
                else "Verify of %s %s" % (name, word)
            ),
            "trouble",
            yes=(
                D._yes(VERIFY_AGAIN, _run_effect(owner, steps_all)) if can_run else None
            ),
            no=D._no(LEAVE_IT, "Off the list; it stays on the Verify board"),
            acts=acts,
            look_at={"text": reason} if reason else None,
            folds=[details],
            extras=extras,
            subject=subject,
        )
    if state or plan.get("state") != "due" or not steps_all:
        return None
    # Shipped, and nobody has checked it since: the check after the merge.
    acts["yes"] = acts["again"]
    acts["no"] = [D._local("dismiss")]
    return D._card(
        ctx,
        "verify",
        "verify:%s@due:%s" % (pid, plan.get("live_at") or ""),
        owner,
        D._num(plan.get("live_at")),
        "%s is live: time to check it works" % name,
        "to_check",
        yes=D._yes("Verify it", _run_effect(owner, steps_all)),
        no=D._no(LEAVE_IT, "Off the list; it stays on the Verify board"),
        acts=acts,
        look_at=_look_at_step(steps_all),
        folds=[_steps_fold(steps_all), details],
        extras=extras,
        subject=subject,
    )


def _run_effect(owner: str, steps: List[dict]) -> str:
    if owner:
        return "Its session's agent checks its work again"
    return "Starts a session that walks its %s" % _plural(len(steps), "step")


# --------------------------------------------------------------------------- #
# A plan waiting for Go
# --------------------------------------------------------------------------- #
def plan_card(ctx: "D._Ctx", row: dict) -> Optional[dict]:
    """A Plan-first session that wrote its plan and waits for Go (the row's
    ``redzone.plan_pending``: the planned-file count, zero once it moved on)."""
    rz = row.get("redzone") if isinstance(row.get("redzone"), dict) else {}
    try:
        n = int(rz.get("plan_pending") or 0)
    except (TypeError, ValueError):
        n = 0
    if n <= 0 or str(row.get("activity") or "") == "working":
        return None
    title = str(row.get("title") or "")
    since = D._num(row.get("activity_since"))
    yes_w, no_w = D._words("plan", ctx.words)
    acts = {
        "yes": [
            D._post(
                "/api/instances/%s/code-map/go" % D._enc(title),
                {"scope_to_plan": True},
            )
        ],
        "no": [D._send(title, "Change the plan: " + D.NOTE)],
        "zones": [_view(VIEW_MAP, title)],
        "open": [D._open(title)],
    }
    return D._card(
        ctx,
        "plan",
        "plan:%s@%s:%d" % (title, since, n),
        title,
        since,
        D._first(
            D._report(row),
            row.get("purpose") and "Has a plan: %s" % row.get("purpose"),
            "Has a plan for %s and waits for your Go" % _plural(n, "file"),
        ),
        "blocked",
        yes=D._yes(
            yes_w,
            "Starts; only %s" % ("this file" if n == 1 else "these %d files" % n),
        ),
        no=D._no(no_w, "It re-plans with your note", note=True),
        acts=acts,
        look_at={"text": "The plan names %s" % _plural(n, "file")},
        folds=[D._details(row)],
        extras=[
            {"label": "Go with zones…", "op": "zones"},
            {"label": OPEN_SESSION, "op": "open"},
        ],
    )


# --------------------------------------------------------------------------- #
# Checks failed
# --------------------------------------------------------------------------- #
def checks_card(ctx: "D._Ctx", row: dict) -> Optional[dict]:
    """The worktree's check command failed on the current commit (pushing
    waits until it passes), or its pre-commit hook stopped a commit."""
    title = str(row.get("title") or "")
    precommit = row.get("stage") == "interrupt"
    check = row.get("check") if isinstance(row.get("check"), dict) else {}
    failing = check.get("state") == "failed" and not check.get("stale")
    if not precommit and not failing:
        return None
    step = str(row.get("failed_step") or "").strip()
    what = "pre-commit" if precommit else "checks"
    command = str(check.get("command") or "")
    if precommit:
        headline = (
            "Its pre-commit failed at “%s”, so the commit did not happen" % step
            if step
            else "Its pre-commit failed, so the commit did not happen"
        )
        since = D._num(row.get("failed_at")) or D._num(row.get("activity_since"))
        key = "checks:%s@%s:pre:%s" % (title, since, step)
        look = step and "Look at: the pre-commit step “%s”" % step
    else:
        rc = check.get("rc")
        headline = (
            "Its checks failed (%s exited with %s); pushing waits until they pass"
            % (command, rc)
            if command and rc not in (None, "")
            else "Its checks failed; pushing waits until they pass"
        )
        since = D._num(check.get("finished")) or D._num(row.get("activity_since"))
        key = "checks:%s@%s:%s" % (title, check.get("sha") or "", since)
        look = command and "The check command: %s" % command
    acts: Dict[str, List[dict]] = {
        "yes": [
            D._send(
                title,
                "The %s failed%s. Find out why, fix it, and run %s again."
                % (
                    what,
                    " at “%s”" % step if step else "",
                    "the commit" if precommit else "the checks",
                ),
            )
        ],
        "no": [D._local("dismiss")],
        "open": [D._open(title)],
    }
    extras = [{"label": OPEN_SESSION, "op": "open"}]
    if not precommit:
        acts["rerun"] = [D._post("/api/instances/%s/check" % D._enc(title))]
        extras.insert(0, {"label": "Run the checks again", "op": "rerun"})
    return D._card(
        ctx,
        "checks",
        key,
        title,
        since,
        headline,
        "trouble",
        yes=D._yes(
            PLEASE_FIX,
            "The agent finds out why, fixes it and runs %s again"
            % ("the commit" if precommit else "them"),
        ),
        no=D._no(
            LEAVE_IT,
            (
                "Off the list; nothing is committed"
                if precommit
                else "Off the list; pushing still waits until they pass"
            ),
        ),
        acts=acts,
        look_at={"text": look} if look else None,
        folds=[D._details(row)],
        extras=extras,
    )


# --------------------------------------------------------------------------- #
# Wiring
# --------------------------------------------------------------------------- #
#: Outbox ``waiting`` kinds built here (``decisions.build`` asks this first).
WAITING_BUILDERS = {
    "unattended": scheduled_failure_card,
    "todo": todo_card,
}


def row_cards(ctx: "D._Ctx", row: dict) -> List[dict]:
    """The cards one live session row raises here: its Verify, failing
    checks, a plan waiting for Go — and the asks of
    :mod:`backend.web.core.decision_kinds` (setup, budget, scope, the
    branch moved, the PR's checks)."""
    from backend.web.core import decision_kinds as _kinds

    out: List[dict] = []
    for fn in (verify_card, checks_card, plan_card, *_kinds.ROW_BUILDERS):
        got = fn(ctx, row)
        # A builder answers a card, None, or (one card a file) a list.
        out.extend(c for c in (got if isinstance(got, list) else [got]) if c)
    return out
