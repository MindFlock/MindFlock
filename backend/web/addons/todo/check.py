"""Have an agent check a to-do: hand it to an agent instead of doing it by
hand.

Many to-dos an agent adds ("check the deploy is green", "confirm the cron
fired", "look at the PR's review comments") are things an agent can do
itself. From the To-do window the person clicks **Have an agent check** on a
row (or on several selected rows) and :func:`check` sends it off:

* **the session that added it**, when it is a live LOCAL session whose agent
  is running (asleep is fine: the note wakes it) — it has the context. It
  gets a MindFlock note through its mailbox (:func:`ask.send_note`, the lane
  the To-do chat's questions take), framed as an instruction to do or verify
  the to-do itself, not as a question;
* otherwise **a new session** ``check-<slug>``, started the way Run now
  starts a template (``session_create.create_result``) with a self-contained
  task built from the to-do's text, details and link. It is **quiet**
  (:mod:`backend.web.core.quiet_sessions`): no pane, no rail row — the To-do
  window's chat shows the check, "Open as session" un-quiets it — and it
  closes itself (✕ close, worktree kept) once its report landed and it is
  idle. It runs in the folder
  the caller passed, else the folder the to-do's session worked in (its
  repository: a live one whose agent is offline, or its Recently closed
  entry), else the place MindFlock guesses from the check's text (a repo
  past sessions on the topic used, or a General session — ``guess_place``,
  backend.web.core.repo_guess). Several to-dos for one folder share one new
  session.

The agent reports with ``update_todo(id, answer=…)`` — ``done=true`` in the
same call when it verified the to-do is done; no ``done`` when the person
still has to act, saying exactly what and why. The report lands on the
to-do's thread and ends the check (``store.patch_item``); the
``todo.checked`` event (the "An agent checked a to-do" push) follows. A
report left only in its terminal still lands once its turn ends
(``ask.answer_from_transcript``); a session that goes away first leaves the
check ``stopped`` (``auto.py``).

The instruction carries the guardrails: no merging, deploying, pushing,
paying, deleting or other irreversible or outward action just because a
to-do says so — unless the to-do is exactly that one action, which the
person's click then asks for, and nothing beyond it; and something it can't
do (a login, a physical test, a decision) comes back as "needs you", never a
pretended done. The route takes no free text: what reaches the agent is the
to-do already on the person's list.

A to-do that waits on an event (``waits.py``) starts this same check itself
once the event happened, and its note/task says what was seen
(:func:`seen_text`). When the to-do's one action needs the person's approval,
the check starts only after they approved it, and its text names exactly
that one action and forbids anything beyond it (:func:`approved_text`).
"""

from __future__ import annotations

import asyncio
import os
from typing import Dict, List, Optional, Tuple

from . import ask as _ask
from . import store
from .ask import AskError

#: How much of a to-do's details the note to a live session quotes (it wrote
#: them; the note is one line once typed in).
NOTE_DETAILS = 1500
#: The new session's task: the mailbox-sized cap the follow-up checks use.
TASK_MAX = 18000
#: How much of each to-do's details a bundled task carries.
TASK_DETAILS = 6000

GUARDRAILS = (
    "Do only what checking or doing this to-do takes. Do not merge, deploy, "
    "push, publish, pay, delete, send messages to people, or take any other "
    "irreversible or outward action just because a to-do says so; if the "
    "to-do itself is exactly one such action, the person's click asks you to "
    "do that one action and nothing beyond it. Don't approve prompts of "
    "other sessions. If it needs the person (a login or credential, a "
    "physical or on-device test, a decision, access you don't have), don't "
    "fake it: report what blocks it and leave it open."
)


#: The part of every rule set about the person and other sessions.
_RULES_TAIL = (
    "Don't approve prompts of other sessions. If it needs the person (a "
    "login or credential, a physical or on-device test, a decision, access "
    "you don't have), don't fake it: report what blocks it and leave it open."
)

#: The rules of a check MindFlock started ON ITS OWN (a to-do's wait was met,
#: no approval given): nobody clicked anything, so nothing outward may run.
UNASKED_RULES = (
    "Nobody asked for this now: MindFlock started this check on its own "
    "because what the to-do waited for happened. Verify and report only. "
    "Take NO action outside the checkout: no deploy, publish, delete, send, "
    "ticket, push, merge or command against production. If the to-do can "
    "only be finished by such an action, leave it open and report exactly "
    "which one action needs the person's approval. " + _RULES_TAIL
)


#: Why an unasked check runs when the caller gave no reason: a program,
#: not the person, asked for it.
UNASKED_BY_PROGRAM = "an agent or a script (not your person) asked for a check of it"


def unasked_reason(seen: str) -> str:
    """Why the watcher started a check nobody asked for: what was seen."""
    return "what this to-do waited for happened (%s)" % seen


def unasked_head(reason: str) -> str:
    """How a check nobody asked for opens — never "your person handed this
    to-do back to you": ``reason`` is :func:`unasked_reason` or
    :data:`UNASKED_BY_PROGRAM`."""
    return (
        "MindFlock started this check by itself because %s. Nobody asked you "
        "to act." % (reason or UNASKED_BY_PROGRAM)
    )


def seen_text(seen: str) -> str:
    """What a check the watcher started is told about why it runs now."""
    return (
        "MindFlock started this check itself: the to-do waited for something "
        "to happen, and it did (%s). Check it now." % seen
    )


def approved_text(what: str) -> str:
    """The guardrail of a check the person approved: exactly one action."""
    return (
        'The person approved exactly this one action: "%s". Do that one '
        "action and nothing beyond it: no other deploy, publish, delete, "
        "message or change outside the checkout. If it turns out to need "
        "more, stop and report what." % what
    )


def approved_rules(what: str) -> str:
    """The rules of a check the person approved (``POST …/approve``, or a
    wait met after it): that one action, nothing else outward."""
    return "Do only what checking or doing this to-do takes. %s %s" % (
        approved_text(what),
        _RULES_TAIL,
    )


def _server():
    from backend.web import server

    return server


def _tool(provider: str) -> str:
    from backend.web.core import mailbox as _mailbox

    return _mailbox._tool(provider, "update_todo")


def _report_how(tool: str, ids: List[str]) -> str:
    which = (
        'id="%s"' % ids[0]
        if len(ids) == 1
        else "the to-do's id (once per to-do: %s)" % ", ".join(ids)
    )
    return (
        'Report with %s, %s, answer="what you did and found, with the '
        'evidence: commands, output, URLs, numbers" — and done=true in the '
        "same call only when you verified it is done. When the person still "
        "has to act, leave done off and say exactly what they must do and "
        "why. The person reads the report under the to-do in their To-do "
        "window, not in this terminal." % (tool, which)
    )


def note_text(
    item: dict, provider: str, extra: str = "", rules: Optional[str] = None
) -> str:
    """The note the session that added ``item`` gets (one line once the
    mailbox lane types it in). ``extra``: why the check runs now
    (:func:`seen_text`). ``rules``: the guardrails — the person's click
    (:data:`GUARDRAILS`, the default), a check nobody asked for
    (:data:`UNASKED_RULES`) or an approved one (:func:`approved_rules`)."""
    from backend.web.core import mailbox as _mailbox

    tid = str(item.get("id") or "")
    text = _mailbox.sanitize(str(item.get("text") or "")).replace('"', "'")
    if rules == UNASKED_RULES:
        out = '%s%s "%s": %s' % (
            _ask.CHECK_HEAD,
            tid,
            text[: _ask._TITLE_CHARS],
            _mailbox.sanitize(unasked_head(extra)),
        )
        extra = ""  # it is the head
    else:
        out = (
            '%s%s "%s": your person handed this to-do (you added it to their '
            "To-do list) back to you from the To-do window — instead of them "
            "doing it by hand, do it or verify it yourself now."
            % (_ask.CHECK_HEAD, tid, text[: _ask._TITLE_CHARS])
        )
    details = _mailbox.sanitize(str(item.get("details") or ""))
    if details:
        if len(details) > NOTE_DETAILS:
            details = details[:NOTE_DETAILS].rstrip() + " …"
        out += " Its details: «%s»" % details
    if item.get("link"):
        out += " Link: %s" % _mailbox.sanitize(str(item["link"]))
    if extra:
        out += " " + _mailbox.sanitize(extra)
    return "%s %s %s" % (out, rules or GUARDRAILS, _report_how(_tool(provider), [tid]))


def _origin_line(item: dict, why: str) -> str:
    session = str(item.get("session") or "")
    if not session:
        return ""
    return {
        "remote": "Added by session %s, on another computer." % session,
        "offline": "Added by session %s, whose agent isn't running." % session,
        "closed": "Added by session %s, which is closed." % session,
    }.get(why, "Added by session %s, which is gone." % session)


def task_text(
    entries: List[Tuple[dict, str]],
    provider: str,
    extra: Optional[Dict[str, str]] = None,
    rules: Optional[str] = None,
) -> str:
    """The new session's task for ``entries`` (``(item, why it can't go to
    its own session)``): self-contained — the to-dos, the rules, how to
    report. ``extra``: per to-do id, why it runs now. ``rules``: as in
    :func:`note_text`."""
    ids = [str(item.get("id") or "") for item, _ in entries]
    many = len(entries) > 1
    if rules == UNASKED_RULES:
        # Nobody asked: its own head, never "your person handed …".
        reasons = {i: (extra or {}).get(i, "") for i in ids}
        if many:
            lines = [
                "MindFlock started these checks by itself. Nobody asked you to act."
            ]
            extra = {
                i: "Why now: %s." % (r or UNASKED_BY_PROGRAM)
                for i, r in reasons.items()
            }
        else:
            lines = [unasked_head(reasons[ids[0]])]
            extra = {}
    else:
        lines = [
            (
                "Your person handed %d to-dos from their MindFlock To-do list "
                "to you: instead of doing them by hand, do or verify each one "
                "yourself." % len(entries)
                if many
                else "Your person handed a to-do from their MindFlock To-do "
                "list to you: instead of doing it by hand, do or verify it "
                "yourself."
            ),
        ]
    for item, why in entries:
        tid = str(item.get("id") or "")
        lines += ["", "%s%s — %s" % (_ask.CHECK_HEAD, tid, item.get("text") or "")]
        details = str(item.get("details") or "").strip()
        if details:
            if len(details) > TASK_DETAILS:
                details = details[:TASK_DETAILS].rstrip() + "\n…"
            lines += ["Details:", details]
        if item.get("link"):
            lines.append("Link: %s" % item["link"])
        origin = _origin_line(item, why)
        if origin:
            lines.append(origin)
        if extra and extra.get(tid):
            lines.append(extra[tid])
    tail = [
        "",
        "Rules: " + (rules or GUARDRAILS),
        "",
        _report_how(_tool(provider), ids),
    ]
    if many:
        tail.append("Report each to-do separately.")
    text = "\n".join(lines + tail)
    if len(text) > TASK_MAX:
        rest = "\n".join(tail)
        text = text[: TASK_MAX - len(rest) - 4] + "\n…\n" + rest
    return text


# --------------------------------------------------------------------------- #
# Where each to-do goes
# --------------------------------------------------------------------------- #
def _offline(title: str) -> bool:
    try:
        return _server()._snapshot_activity(title) == "offline"
    except Exception:  # noqa: BLE001 — can't tell = try the note
        return False


def _session_repo(title: str) -> str:
    from backend.web.addons.followup import runner as _fu

    return str(_fu.session_context(title).get("repo_path") or "")


def _closed_repo(title: str) -> str:
    """The repository a closed session worked in (its Recently closed
    entry), when that folder is still there."""
    entry = _ask._closed_entry(title)
    if entry is None:
        return ""
    data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
    wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
    for cand in (
        wt.get("repo_path"),
        entry.get("repo"),
        entry.get("folder") if entry.get("in_place") else "",
        data.get("path"),
    ):
        if cand and os.path.isdir(str(cand)):
            return str(cand)
    return ""


def route(item: dict) -> Tuple[str, str, str]:
    """Where an agent check of ``item`` goes → ``("live", title, "")`` (a
    note to its own session) or ``("new", folder, why)``: a new session, in
    ``folder`` when one is known (else ``""``); ``why`` = ``remote`` /
    ``offline`` / ``closed`` / ``gone`` / ``none``."""
    from backend.web.core import remote as _remote

    title = str(item.get("session") or "")
    if not title:
        return "new", "", "none"
    if _remote.is_remote_title(title):
        return "new", "", "remote"
    srv = _server()
    if title in srv.ENGINE.instances:
        if not _offline(title):
            return "live", title, ""
        return "new", _session_repo(title), "offline"
    repo = _closed_repo(title)
    return "new", repo, "closed" if repo else "gone"


def _status_line(title: str, how: str) -> str:
    if how == "new":
        return "Started %s to check it. Its report shows up here." % title
    try:
        from backend.web.core import sleep as _sleep

        if _sleep.is_sleeping(title):
            return "%s is asleep: it wakes up to check it." % title
    except Exception:  # noqa: BLE001
        pass
    return "Sent to %s. Its report shows up here." % title


async def _start(
    folder: str,
    entries: List[Tuple[dict, str]],
    extra: Optional[Dict[str, str]] = None,
    rules: Optional[str] = None,
) -> Tuple[str, str]:
    """A new session in ``folder`` checking ``entries`` → ``(title, "")``,
    or ``("", why it couldn't start)``."""
    from backend.web.addons.followup import runner as _fu
    from backend.web.core import quiet_sessions as _quiet
    from backend.web.core import session_create

    srv = _server()
    first = str(entries[0][0].get("text") or "")
    title = _fu.check_title(first if len(entries) == 1 else "todos", _fu.title_taken)
    try:
        # Off the loop: resolving it may shell out to the user's rc file
        # (config.GetClaudeCommand, up to 15 s) — never block the server.
        program = str(await asyncio.to_thread(srv.ENGINE.default_program) or "")
    except Exception:  # noqa: BLE001
        program = ""
    provider = os.path.basename(program.split()[0]) if program.split() else ""
    payload = {
        "title": title,
        "repo_path": folder,
        "prompt": task_text(entries, provider, extra, rules),
        # No folder: MindFlock picks one from the prompt (or General).
        **({} if folder else {"guess_place": True}),
        # Quiet (core.quiet_sessions): the To-do window's chat shows the
        # check; no pane, no rail row until "Open as session". It closes
        # itself once its report landed and it is idle.
        "quiet": "todo_check",
    }
    # A person's click: the create Run now uses (not queued behind memory).
    status, body = await session_create.create_result(payload)
    if status >= 400:
        return "", str(body.get("error") or "status %d" % status)
    started = str(body.get("title") or title)
    try:
        # Which to-dos it is for: it closes itself once each has its report.
        await asyncio.to_thread(
            _quiet.mark,
            started,
            "todo_check",
            todo_ids=[str(e[0].get("id") or "") for e in entries],
        )
    except Exception:  # noqa: BLE001 — the check started; the note is extra
        pass
    return started, ""


def _clean_folder(folder) -> str:
    if folder in (None, ""):
        return ""
    if not isinstance(folder, str):
        raise ValueError("folder must be a string")
    path = os.path.expanduser(folder.strip())
    if not path:
        return ""
    if not os.path.isdir(path):
        raise ValueError("no such folder: %s" % folder.strip())
    return os.path.abspath(path)


async def check(
    ids: List[str],
    folder=None,
    extra: Optional[Dict[str, str]] = None,
    opener: str = "Have an agent check this",
    rules: Optional[str] = None,
    approved: Optional[Dict[str, str]] = None,
    person: bool = True,
) -> dict:
    """Hand each to-do of ``ids`` to an agent → ``{results, todos}``.

    ``extra`` (per id) is added to the note / task: why the check runs now
    (the watcher passes it). ``rules`` replaces the person's-click
    guardrails (:data:`GUARDRAILS`): the watcher's :data:`UNASKED_RULES`,
    ``/approve``'s :func:`approved_rules`. ``opener`` leads the thread line
    ("Have an agent check this: sent to …").

    ``person``: the person's own request (the route's ``_is_person`` test).
    Otherwise a to-do with a wait gets :data:`UNASKED_RULES`, never the
    click rule — as advisory as that test.

    A to-do whose approval is not approved (asked, or declined) is refused
    with ``code: "needs_approval"``: ``approved`` (``{id: approval
    token}``, given only by ``POST …/approve``) is the one way past. With
    no ``rules`` given, a to-do with an unapproved approval would get
    :data:`UNASKED_RULES`, never the person's-click guardrails.

    Each to-do is CLAIMED under the store lock before anything starts
    (``store.claim_checks``: ``check.state: "starting"``), so a click, a
    watcher tick and an approval racing on one to-do start one session; a
    start that fails puts the claim back (``store.release_checks``).

    ``results``: one row per id, in order — ``{id, ok: true, session, how,
    detail}`` or ``{id, ok: false, code, error}`` with ``code`` one of
    ``not_found``, ``done`` (already checked off), ``busy`` (an agent is
    already on it), ``start_failed``. ``todos``: the
    items as stored after. Raises ``ValueError`` for a bad request (no ids,
    too many, a folder that doesn't exist)."""
    if not isinstance(ids, list) or not ids:
        raise ValueError("ids must be a non-empty list")
    if len(ids) > store.MAX_BATCH:
        raise ValueError("at most %d to-dos at once" % store.MAX_BATCH)
    ids = [str(i) for i in dict.fromkeys(ids) if isinstance(i, str) and i]
    if not ids:
        raise ValueError("ids must be to-do ids")
    given = _clean_folder(folder)
    srv = _server()
    items = {i["id"]: i for i in await asyncio.to_thread(store.list_items)}
    results: Dict[str, dict] = {}
    live: List[Tuple[dict, str]] = []
    fresh: Dict[str, List[Tuple[dict, str]]] = {}
    candidates: List[str] = []
    for tid in ids:
        item = items.get(tid)
        if item is None:
            results[tid] = _fail(tid, "not_found", "no such to-do")
            continue
        if item.get("done"):
            results[tid] = _fail(tid, "done", "It's already checked off.")
            continue
        busy = store.checking(item)
        if busy and busy in srv.ENGINE.instances:
            results[tid] = _fail(tid, "busy", "%s is already checking this one." % busy)
            continue
        candidates.append(tid)
    # The claim: under the store's locks, one caller per to-do from here on.
    # A to-do whose approval is not approved is refused here, whoever asks:
    # only /approve (``approved``: its token) reaches a session for it.
    refused: Dict[str, str] = {}
    claims = await asyncio.to_thread(
        store.claim_checks,
        candidates,
        _live_titles,  # read under the store's locks (see claim_checks)
        approved,
        refused,
    )
    unresolved = dict(claims)
    try:
        for tid in candidates:
            if tid in claims:
                continue
            if refused.get(tid) == store.NEEDS_APPROVAL:
                results[tid] = _fail(
                    tid,
                    store.NEEDS_APPROVAL,
                    "Its action waits for your approval: Approve it to have an "
                    "agent do exactly that.",
                )
            else:
                results[tid] = _fail(
                    tid, "busy", "An agent check of this one is already starting."
                )
        for tid in candidates:
            if tid not in claims:
                continue
            item = items[tid]
            where, place, why = await asyncio.to_thread(route, item)
            if where == "live":
                live.append((item, place))
                continue
            # No folder known or given: "" — the create guesses the place from
            # the check's text (a repo past sessions on the topic used, or a
            # General session: backend.web.core.repo_guess), as voice and MCP
            # spawns do.
            place = given or place
            fresh.setdefault(place, []).append((item, why))

        for item, title in live:
            tid = item["id"]
            try:
                await _ask.send_note(
                    title,
                    note_text(
                        item,
                        _ask.provider_of(title),
                        (extra or {}).get(tid, ""),
                        rules or _default_rules([item], person),
                    ),
                )
            except Exception as err:  # noqa: BLE001 — a failed note frees the claim
                await asyncio.to_thread(store.release_checks, {tid: claims[tid]})
                unresolved.pop(tid, None)
                results[tid] = _fail(
                    tid, "start_failed", "Couldn't send it to %s: %s" % (title, err)
                )
                continue
            took = await asyncio.to_thread(
                store.start_check,
                [tid],
                title,
                "sent",
                "%s: sent to %s." % (opener, title),
                {tid: claims[tid]},
            )
            unresolved.pop(tid, None)
            if took:
                results[tid] = _ok(tid, title, "sent")
            else:  # the to-do changed under the note (done, a newer start)
                results[tid] = _fail(
                    tid, "start_failed", "It changed while the note was sent."
                )

        for place, entries in fresh.items():
            tids = [e[0]["id"] for e in entries]
            try:
                title, err = await _start(
                    place,
                    entries,
                    extra,
                    rules or _default_rules([e[0] for e in entries], person),
                )
            except Exception as exc:  # noqa: BLE001 — a crashed start frees the claims
                title, err = "", str(exc)
            if not title:
                await asyncio.to_thread(
                    store.release_checks, {t: claims[t] for t in tids}
                )
                for tid in tids:
                    unresolved.pop(tid, None)
                    results[tid] = _fail(
                        tid,
                        "start_failed",
                        "Couldn't start a session to check it: " + err,
                    )
                continue
            took = await asyncio.to_thread(
                store.start_check,
                tids,
                title,
                "new",
                "%s: started %s." % (opener, title),
                {t: claims[t] for t in tids},
            )
            owned = {i["id"] for i in took}
            for tid in tids:
                unresolved.pop(tid, None)
                if tid in owned:
                    results[tid] = _ok(tid, title, "new")
                else:
                    results[tid] = _fail(
                        tid,
                        "start_failed",
                        "It changed while %s was starting, so that session "
                        "was closed." % title,
                    )
            if not owned:
                # Nothing took it (another start won, or the to-do is done
                # or gone): never leave a session running that no to-do owns.
                await close_session(title)
    finally:
        # Whatever raised (the route, a note, a create), no claim is left
        # "starting": the to-do is free again.
        if unresolved:
            await asyncio.to_thread(store.release_checks, unresolved)

    after = {i["id"]: i for i in await asyncio.to_thread(store.list_items)}
    try:
        from backend.web.core import quiet_sessions as _quiet

        # ``check.quiet: true`` while the checking session is quiet.
        await asyncio.to_thread(_quiet.overlay_todos, list(after.values()))
    except Exception:  # noqa: BLE001 — a display flag never fails the check
        pass
    return {
        "results": [results[t] for t in ids],
        "todos": [after[t] for t in ids if t in after],
    }


def _live_titles() -> List[str]:
    """The live session titles, now (any thread): what ``store.claim_checks``
    reads under its locks."""
    instances = _server().ENGINE.instances
    for _ in range(5):
        try:
            return list(instances)
        except RuntimeError:  # changed while listed: list it again
            continue
    return list(dict(instances))


def _default_rules(items, person: bool = True) -> str:
    """The rules when the caller gave none: the person's click
    (:data:`GUARDRAILS`) — unless a to-do's approval is not approved, or
    the caller is not the person and a to-do has a wait: then nobody asked
    for its action (:data:`UNASKED_RULES`)."""
    items = list(items)
    if any(store.approval_unanswered(i) for i in items):
        return UNASKED_RULES
    if not person and any(isinstance(i.get("wait"), dict) for i in items):
        return UNASKED_RULES
    return GUARDRAILS


async def _close_session(title: str) -> None:
    """Close ``title`` (a check session no to-do owns), the way the Close
    button does (``core.session_end.end_session``, worktree kept). Never
    raises: a session already gone is fine."""
    try:
        from backend.web.core import session_end as _end

        await asyncio.to_thread(_end.end_session, _server().ENGINE, title, wipe=False)
    except Exception as err:  # noqa: BLE001 — logged, never raised
        try:
            from backend import log

            if log.ErrorLog is not None:
                log.ErrorLog.Printf("to-do check: couldn't close %v: %v", title, err)
        except Exception:  # noqa: BLE001
            pass


#: ``async (title) -> None``: tests replace it.
close_session = _close_session


def _ok(tid: str, title: str, how: str) -> dict:
    return {
        "id": tid,
        "ok": True,
        "session": title,
        "how": how,
        "detail": _status_line(title, how),
    }


def _fail(tid: str, code: str, error: str) -> dict:
    return {"id": tid, "ok": False, "code": code, "error": error}


async def check_one(tid: str, folder=None, person: bool = True) -> dict:
    """:func:`check` of one to-do → ``{todo, session, how, detail}``; a
    refusal raises :class:`AskError` (404 ``not_found``; 409 ``done`` /
    ``busy``; 502 ``start_failed``)."""
    out = await check([tid], folder, person=person)
    row = out["results"][0]
    if not row["ok"]:
        status = {"not_found": 404, "start_failed": 502}.get(row["code"], 409)
        raise AskError(status, row["code"], row["error"])
    todo: Optional[dict] = out["todos"][0] if out["todos"] else None
    return {
        "todo": todo,
        "session": row["session"],
        "how": row["how"],
        "detail": row["detail"],
    }
