"""Needs you cards for a session that can't start, or can't go on, because
of its agent (judge 8, finding 1: such a session was missing from Needs you,
which said "Nothing needs you").

* ``sign_in``: its agent isn't signed in (the row's ``agent_block``, why
  ``signed_out``, :mod:`backend.web.core.agent_block`). "Sign in to Codex",
  which sessions wait for it, **Sign in** (opens the session: its terminal
  shows the agent's sign-in, or the sign-in window when the agent quit) and
  **Close the session**. Several sessions that wait for the same agent and
  account make ONE card that names them.
* ``couldnt_start``: a start that failed for good: the agent isn't installed
  here (``agent_block`` why ``missing``, one card per agent too), or it
  refused to start and the start guard gave up (the row's ``agent_start``
  state ``gave_up``). The reason, **Try again** and **Leave it**.

* ``couldnt_start`` too: a start that waited in the launch gate's queue and
  then failed (core.pending's placeholder row with ``start_failed``: there
  is no session behind it). The reason and the words of the request, with
  **Copy the request**. While this server still holds the request
  (``start_failed.held``), **Try again** starts it again exactly once
  (``POST /api/launch-gate/<title>/try-again``) and **Dismiss** takes the
  row away; otherwise **Dismiss** is the only answer.

A start that is only queued, still loading or being retried makes no card.
Each card goes by itself once its session runs: the block or the give-up is
gone from the row. The cards sit in the group for things that stopped
(``trouble``); every other card of a blocked session is held back while it
waits, so the session is one card, this one.

Never a key, a token or login output: the agent's name, the session names
and the reason the row already shows.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set, Tuple

from backend.web.core import decisions as D

__all__ = ["block_of", "cards", "names_line", "MAX_NAMED"]

#: The most sessions a card names before "and N more".
MAX_NAMED = 4


def block_of(row: dict) -> Optional[dict]:
    """The row's ``agent_block``, as the server published it with the row
    (``server._session_snapshot``). A row without one (an older server's,
    a test's) blocks nothing: the reading is never redone here."""
    b = row.get("agent_block")
    return b if isinstance(b, dict) and b.get("why") else None


def _product(agent: str) -> str:
    try:
        from backend.web.addons.connections import agent_product_name

        return agent_product_name(agent) or agent
    except Exception:  # noqa: BLE001
        return agent


def names_line(titles: List[str], one: str, several: str) -> str:
    """ "a waits for it" / "a and b wait for it" / "a, b, c, d and 2 more
    wait for it"."""
    if not titles:
        return ""
    if len(titles) == 1:
        return "%s %s" % (titles[0], one)
    shown = titles[:MAX_NAMED]
    rest = len(titles) - len(shown)
    if rest:
        head = ", ".join(shown) + " and %d more" % rest
    else:
        head = ", ".join(shown[:-1]) + " and " + shown[-1]
    return "%s %s" % (head, several)


def _since(row: dict) -> float:
    return D._num(row.get("activity_since")) or D._num(row.get("created_at"))


def _close_acts(titles: List[str]) -> List[dict]:
    return [D._post("/api/instances/%s/close" % D._enc(t)) for t in titles]


def _close_no(titles: List[str]) -> dict:
    if len(titles) == 1:
        return D._no(
            "Close the session",
            "Closes %s. Its branch stays; Recently closed brings it back" % titles[0],
        )
    return D._no(
        "Close the sessions",
        "Closes all %d. Their branches stay; Recently closed brings them back"
        % len(titles),
    )


def _sign_in_card(ctx, agent: str, profile: str, rows: List[dict]) -> dict:
    titles = [str(r.get("title") or "") for r in rows]
    first = titles[0]
    who = _product(agent)
    exited = any(bool((block_of(r) or {}).get("exited")) for r in rows)
    reported = any((block_of(r) or {}).get("reported") for r in rows)
    if exited:
        effect = "Opens %s's sign-in. Once you are signed in, %s starts again" % (
            who,
            first if len(titles) == 1 else "each session",
        )
    else:
        effect = "Opens %s: %s asks you to sign in in its terminal" % (first, who)
    acts: Dict[str, List[dict]] = {
        "yes": [D._open(first)],
        "no": _close_acts(titles),
        "open": [D._open(first)],
    }
    look = names_line(titles, "waits for it", "wait for it")
    if reported:
        look += ". %s said its login failed" % who
    return D._card(
        ctx,
        "sign_in",
        "signin:%s@%s" % (agent, profile),
        first,
        min(_since(r) for r in rows) or ctx.now,
        "Sign in to %s" % who,
        "trouble",
        yes=D._yes("Sign in", effect),
        no=_close_no(titles),
        acts=acts,
        look_at={"text": look},
        folds=[D._details(rows[0])],
        extras=[{"label": "Open session", "op": "open"}],
        agent=agent,
        sessions=titles,
        exited=exited,
    )


def _missing_card(ctx, agent: str, rows: List[dict]) -> dict:
    titles = [str(r.get("title") or "") for r in rows]
    first = titles[0]
    who = _product(agent)
    since = min(_since(r) for r in rows) or ctx.now
    acts: Dict[str, List[dict]] = {
        "yes": [D._send(t, "") for t in titles],
        "no": [D._local("dismiss")],
        "open": [D._open(first)],
    }
    return D._card(
        ctx,
        "couldnt_start",
        "missing:%s@%s" % (agent, int(since)),
        first,
        since,
        "%s isn't installed on this computer, so its agent couldn't start" % who,
        "trouble",
        yes=D._yes(
            "Try again",
            "Starts the agent again. Install %s first (Settings, Agents)" % who,
        ),
        no=D._no("Leave it", "Stays as it is; the work and the branch stay"),
        acts=acts,
        look_at={
            "text": names_line(
                titles, "couldn't start because of it", "couldn't start because of it"
            )
        },
        folds=[D._details(rows[0])],
        extras=[{"label": "Open session", "op": "open"}],
        agent=agent,
        sessions=titles,
    )


def _gave_up_card(ctx, row: dict) -> dict:
    title = str(row.get("title") or "")
    start = row.get("agent_start") if isinstance(row.get("agent_start"), dict) else {}
    since = _since(row) or ctx.now
    text = D._one_line(start.get("text") or "", 200)
    reason = text.split(":", 1)[1].strip() if ":" in text else text
    return D._card(
        ctx,
        "couldnt_start",
        "gaveup:%s@%s" % (title, start.get("cause") or ""),
        title,
        since,
        D._first(
            reason and "Its agent couldn't start: %s" % reason.rstrip("."),
            "Its agent couldn't start",
        ),
        "trouble",
        yes=D._yes(
            "Try again",
            "Starts the agent again; its task is kept until it starts",
        ),
        no=D._no("Leave it", "Stays as it is; the work and the branch stay"),
        acts={
            "yes": [D._send(title, "")],
            "no": [D._local("dismiss")],
            "open": [D._open(title)],
        },
        look_at=(
            {"text": D._one_line(start.get("detail") or "", 200)}
            if start.get("detail")
            else None
        ),
        folds=[D._details(row)],
        extras=[{"label": "Open session", "op": "open"}],
    )


#: What Dismiss on a failed queued start does.
#: The line of a session whose queued start failed: the desktop's own word
#: for it (frontend lib/sessionState START_FAILED_LABEL).
START_FAILED_WORD = "Couldn't start"
DISMISS_EFFECT = "Takes it off the list; nothing starts"


def _queued_failed_card(ctx, row: dict) -> dict:
    """A queued start that failed: no session, only its placeholder row."""
    title = str(row.get("title") or "")
    failed = (
        row.get("start_failed") if isinstance(row.get("start_failed"), dict) else {}
    )
    at = D._num(failed.get("at")) or ctx.now
    reason = D._one_line(failed.get("error") or "", 200).rstrip(".")
    words = str(failed.get("words") or failed.get("prompt_preview") or "").strip()
    held = failed.get("held") is True
    enc = D._enc(title)
    dismiss = [D._post("/api/launch-gate/%s/cancel" % enc)]
    copy = [{"label": "Copy the request", "op": "copy", "text": words}] if words else []
    common = dict(
        look_at={"text": words} if words else None,
        extras=copy,
        words=words,
        held=held,
        # The session's line says what the card says (decisions
        # session_line): "Couldn't start", never "Waits" or "Starting".
        line=D.session_line("failed", START_FAILED_WORD),
    )
    headline = D._first(
        reason and "It couldn't start: %s" % reason, "It couldn't start"
    )
    key = "queued:%s@%s" % (title, int(at))
    if held:
        return D._card(
            ctx,
            "couldnt_start",
            key,
            title,
            at,
            headline,
            "trouble",
            yes=D._yes("Try again", "Starts it again, once, with the same request"),
            no=D._no("Dismiss", DISMISS_EFFECT),
            acts={
                "yes": [D._post("/api/launch-gate/%s/try-again" % enc)],
                "no": dismiss,
                "copy": [D._local("copy")],
            },
            **common,
        )
    return D._card(
        ctx,
        "couldnt_start",
        key,
        title,
        at,
        headline,
        "trouble",
        yes=D._yes("Dismiss", DISMISS_EFFECT + "; copy its words first"),
        no=None,
        acts={"yes": dismiss, "copy": [D._local("copy")]},
        **common,
    )


def cards(ctx, rows: Iterable[dict]) -> Tuple[List[dict], Set[str]]:
    """The cards, and the titles they speak for (every other card of those
    sessions is held back while they wait). Rows of another computer and
    starts still being made never count."""
    signed: Dict[Tuple[str, str], List[dict]] = {}
    missing: Dict[str, List[dict]] = {}
    out: List[dict] = []
    titles: Set[str] = set()
    live = [
        r
        for r in rows
        if isinstance(r, dict)
        and r.get("title")
        and not r.get("device")
        and not r.get("pending")
    ]
    live.sort(key=lambda r: (_since(r), str(r.get("title"))))
    # A queued start that failed: its placeholder row (core.pending) is
    # the only thing left of it. A start only queued or loading has no
    # ``start_failed`` and no card.
    for r in rows:
        if not (
            isinstance(r, dict)
            and r.get("pending")
            and not r.get("device")
            and r.get("title")
            and isinstance(r.get("start_failed"), dict)
            and r["start_failed"].get("error")
        ):
            continue
        try:
            out.append(_queued_failed_card(ctx, r))
            titles.add(str(r.get("title")))
        except Exception:  # noqa: BLE001 — one odd row, not the list
            continue
    for r in live:
        title = str(r.get("title"))
        b = block_of(r)
        if b:
            agent = str(b.get("name") or "")
            if b.get("why") == "signed_out":
                key = (agent, str(r.get("profile_effective") or ""))
                signed.setdefault(key, []).append(r)
            else:
                missing.setdefault(agent, []).append(r)
            titles.add(title)
            continue
        start = r.get("agent_start")
        if isinstance(start, dict) and start.get("state") == "gave_up":
            try:
                out.append(_gave_up_card(ctx, r))
                titles.add(title)
            except Exception:  # noqa: BLE001 — one odd row, not the list
                continue
    for (agent, profile), group in signed.items():
        out.append(_sign_in_card(ctx, agent, profile, group))
    for agent, group in missing.items():
        out.append(_missing_card(ctx, agent, group))
    return out, titles
