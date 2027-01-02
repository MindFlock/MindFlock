"""``GET /api/decisions``: every card that waits on the person, built once.

The stack, the tile's compact card, the route line and the phone all draw the
same cards from here (SPEC §6.1–6.2). Nothing is detected twice: the cards are
built on top of the server's ONE "needs the person" list — the ``waiting``
group of ``GET /api/outbox`` (:mod:`backend.web.core.outbox`: a dialog, a
question asked in prose, a ship you asked to see first, a team run's asks, a
route stop parked on you, a run that started by itself and failed, a to-do
that waits for Approve, MindFlock's own memory ask) — plus the per-session
facts the outbox leaves to its readers: a route halted on a failed stop or
paused at a halt point, a "Ready to check" card (``addons/todo/review.py``),
a Verify waiting on a person, a follow-up that came back, an agent that
closed, pushed work ready for a PR.

A card (the contract, docs/web-api.md "Decisions")::

    {id, kind, glyph, band, session{title, lineage_id, agent, agent_logo,
     device, lead?} | null, subject, age_text, since, headline,
     look_at{text, kind?, open_url?} | null, folds[{id, title, counts?, body}],
     review? {...}, yes{label, effect, op, outward, careful} | null,
     no{label, effect, op, note_required} | null, extras[{label, op, key?}],
     choice? {options[{key, label, desc?, op}], more}, short, ref}

* ``short`` and ``ref`` (core.needs_you ``decorate``): the list row's few
  words, and what the card is about (``session:<title>``, ``todo:<id>``…).

* ``id`` is stable for the life of the ask (a hash of what the ask IS: the
  dialog's ask number, the route stop, the review card and its finish time…),
  so an answer can never land on a newer question.
* ``headline`` is what happened, never a generic word: the agent's report
  summary, the dialog's purpose, the stop's "what to do", the failure's
  reason — in that order (:func:`_first`).
* ``age_text`` is only "6 min ago": no agent product, no verb.
* Button ``label`` comes from :data:`BUTTON_WORDS` in the person's word set
  (Plain · Friendly · Casual; Friendly by default, ``ui.button_words`` once
  the switch ships); ``effect`` is plain in every set and computed from what
  the op will really do.
* ``op`` names the action; ``POST /api/decisions/{id}/{op}`` carries it out
  through the endpoint every other surface already uses (the plan is
  :func:`_acts`' calls, run by ``routes/decisions.py``).

PURE: :func:`build` turns the inputs into the cards; :func:`decisions` is the
impure adapter that gathers them from the live server. :func:`watch` taps the
event bus and emits ``decisions.changed`` when the list really changed — no
polling loop of its own.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote

from backend.words import state_word as _state_word
from backend.web.core import answer_block as _ab
from backend.web.core import card_rules as _card_rules
from backend.web.core import carry as _carry
from backend.web.core import prompt_truth as _truth
from backend.web.core import remote_gap as _gap

__all__ = [
    "BANDS",
    "BUTTON_WORDS",
    "WORD_SETS",
    "age_text",
    "build",
    "button_words",
    "decisions",
    "dismiss",
    "find",
    "note_refusal",
    "public",
    "summary",
    "watch",
]

# --------------------------------------------------------------------------- #
# Words
# --------------------------------------------------------------------------- #
#: The three word sets (SPEC §6.2), Friendly the default (OD-44).
WORD_SETS = ("plain", "friendly", "casual")
DEFAULT_WORDS = "friendly"

#: The kinds whose two buttons change with the word set: kind → set →
#: (Yes, No). A No that opens the note form ends in "…" in every set.
BUTTON_WORDS: Dict[str, Dict[str, Tuple[str, str]]] = {
    "review": {
        "plain": ("Looks good", "Send back…"),
        "friendly": ("Looks great", "Not quite…"),
        "casual": ("Ship it", "Nah, fix it…"),
    },
    "permission": {
        "plain": ("Allow once", "Don't allow…"),
        "friendly": ("Sure, just this once", "No thanks…"),
        "casual": ("Sure, once", "Nah…"),
    },
    "failed_stop": {
        "plain": ("Let the agent fix it", "Stop the route…"),
        "friendly": ("Please fix it", "Stop here…"),
        "casual": ("Intern, please fix", "Stop, I'll look…"),
    },
    "paused": {
        "plain": ("Carry on", "Hold it…"),
        "friendly": ("Carry on", "Wait a bit…"),
        "casual": ("Carry on", "Hold up…"),
    },
    "stop": {
        "plain": ("Done", "Not right…"),
        "friendly": ("All good", "Not quite…"),
        "casual": ("Nice", "Nah, redo it…"),
    },
    "plan": {
        "plain": ("Go", "Change the plan…"),
        "friendly": ("Sounds good", "Let's change it…"),
        "casual": ("Go for it", "Nah, re-plan…"),
    },
    "finish_line": {
        "plain": ("Agree", "Change it…"),
        "friendly": ("Sounds good", "Let's change it…"),
        "casual": ("Yep, that's it", "Nah, change it…"),
    },
    "scheduled_failure": {
        "plain": ("Run it again", "Leave it"),
        "friendly": ("Try again", "Leave it"),
        "casual": ("Run it again", "Leave it"),
    },
}
#: The review Yes when nothing ships (OD-52: no "ship it" when nothing ships).
REVIEW_NOTHING_SHIPS = {
    "plain": "Looks good",
    "friendly": "Looks great",
    "casual": "Nice",
}

#: The groups, in the order the list shows them (SPEC §6.4).
BANDS = ("blocked", "trouble", "to_check", "yours")

#: Glyph per kind (SPEC §6.2's icon names).
GLYPHS = {
    "permission": "k-permission",
    "choice": "k-question",
    "question": "k-question",
    "review": "k-review",
    "stop": "k-stop",
    "verify_stop": "k-review",
    "paused": "k-paused",
    "failed_stop": "k-failed",
    "plan": "k-plan",
    "ship": "k-ship",
    "ready_for_pr": "k-ship",
    "finished": "k-review",
    "team_step": "k-plan",
    "scheduled_failure": "k-failed",
    "agent_closed": "st-offline",
    # core.decisions_start: its agent isn't signed in / couldn't start.
    "sign_in": "k-account",
    "couldnt_start": "k-failed",
    "approval": "check",
    "followup": "k-followup",
    "verify": "k-review",
    "memory": "k-move",
    # MindFlock's own questions built elsewhere (MINDFLOCK_ASKS).
    "device_takes": "k-move",
    "memory_move": "k-move",
    "account_switch": "k-account",
    "share_history": "k-account",
    # core.decision_kinds (T-165)
    "setup": "k-permission",
    "budget": "k-paused",
    "scope": "k-permission",
    "branch_moved": "k-ship",
    "pr_checks": "k-failed",
    # core.overlap (T-178)
    "overlap": "merge",
    # core.projects: "Is this the finish line?" (person only)
    "finish_line": "k-plan",
    # core.decisions_home: Home's own questions (judge fault 1)
    "home_held": "k-question",
    "home_interview": "k-question",
    "home_confirm": "k-permission",
    # core.decision_kinds: a sentence that may not have reached the agent.
    "unsent": "k-question",
}

#: How far a Yes on a review can carry the work (SPEC §6.1.1), in words —
#: core.carry's, the one place that also carries it out.
FAR_WORDS = _carry.FAR_WORDS
FAR_OPTIONS = _carry.FAR_OPTIONS  # the five built-in ends
#: Lanes / depths whose work leaves this computer.
OUTWARD = frozenset({"push", "pr", "merge"})

#: A Yes that spends money (a session's budget raised, a team run resumed on
#: a bigger one).
# The cautious default until the owner decides (asked 2026-12-25).
SPENDS_MONEY = "careful"

#: How each kind's Yes may be pressed (SPEC §6.3, OD-85, OD-99). Every kind a
#: builder makes is named here; ``tests/unit/test_yes_keys.py`` pins the
#: table, so a new kind has to choose:
#:
#: * ``plain``    it stays on this computer: Y presses it.
#: * ``outward``  it sends work out of this computer: plain Y never presses
#:   it; Shift+Y does on a clean card (not ``careful``), else a click.
#: * ``careful``  no key at all: only a click.
#: * ``by_card``  the builder decides per card (how far a review or a ship
#:   goes, which stop a route is paused before, which team-run ask it is).
#:
#: :func:`_card` sets ``yes.outward`` / ``yes.careful`` from it, so a builder
#: can never leave an ``outward`` or ``careful`` kind under plain Y.
YES_KEYS = {
    "permission": "plain",
    "choice": "plain",
    "question": "plain",
    "review": "by_card",
    "stop": "plain",
    "verify_stop": "plain",
    "paused": "by_card",
    "failed_stop": "plain",
    "plan": "plain",
    "ship": "by_card",
    "ready_for_pr": "outward",
    # A commit on this computer: nothing leaves it, and it can be undone.
    "finished": "plain",
    "team_step": "by_card",
    "scheduled_failure": "plain",
    "agent_closed": "plain",
    # It opens the session (or the agent's sign-in): nothing leaves.
    "sign_in": "plain",
    "couldnt_start": "plain",
    "approval": "careful",
    "followup": "plain",
    "verify": "plain",
    "checks": "plain",
    "memory": "plain",
    # MindFlock holds back code that may not be the person's and asks
    # (core.setup_trust): only a click on the card approves it, never a key.
    "setup": "careful",
    "budget": SPENDS_MONEY,
    "scope": "plain",
    "branch_moved": "outward",
    "pr_checks": "plain",
    # It only writes down who goes first: nothing is merged, pushed or run.
    "overlap": "plain",
    # It agrees to a project's finish line: written down here, nothing runs
    # or leaves this computer, and the points can be changed afterwards.
    "finish_line": "plain",
    # Home's own questions (core.decisions_home): a place picked, Start right
    # started with its notes: nothing leaves this computer. Home's agent's
    # confirm closes, deletes, merges or pushes: a click only.
    "home_held": "plain",
    "home_interview": "plain",
    "home_confirm": "careful",
    # Send again types a sentence that may have arrived already: only a
    # click, never a key pressed in passing.
    "unsent": "careful",
}

#: MindFlock's own questions that come in built (``build``'s ``cards_in``:
#: core.placement, core.memory_episode, core.limit_switch,
#: providers.profile_home) → their glyph (SPEC §6.2). They are "account or
#: memory asks", so their group is Waiting on you (SPEC §6.4: nothing
#: moves until you answer), never From your list, which is to-dos only.
#: :func:`build` sets both, whatever the builder said.
MINDFLOCK_ASKS = {
    "device_takes": "k-move",
    "memory_move": "k-move",
    "account_switch": "k-account",
    "share_history": "k-account",
}

#: The ids the note form puts into an act's JSON.
NOTE = "{note}"


def button_words() -> str:
    """The word set the person chose (``ui.button_words``), else Friendly."""
    try:
        from backend.config import settings as settings_store

        ui = settings_store.load_settings().ui
        value = str(getattr(ui, "button_words", "") or "").strip().lower()
    except Exception:  # noqa: BLE001 — unreadable settings read as the default
        value = ""
    return value if value in WORD_SETS else DEFAULT_WORDS


def _words(kind: str, words: str) -> Tuple[str, str]:
    table = BUTTON_WORDS[kind]
    return table.get(words) or table[DEFAULT_WORDS]


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def age_text(since: float, now: float) -> str:
    """ "6 min ago" — when it asked or finished; nothing else."""
    if not since or since <= 0:
        return ""
    s = max(0.0, now - since)
    if s < 60:
        return "just now"
    if s < 3600:
        return "%d min ago" % int(s // 60)
    if s < 86400:
        return "%d h ago" % int(s // 3600)
    d = int(s // 86400)
    return "1 day ago" if d == 1 else "%d days ago" % d


#: The label before a card's look-at line, by its kind: a command it wants
#: to run, a file it wants to change; any other look-at has none (its text
#: says what it is). The web's twin: lib/cardFace ``lookLabel``; the phone's:
#: mobile-stack.js ``lookLabel``.
LOOK_LABELS = {"command": "It wants to run:", "file": "The file:"}

#: A claim with no proof ("claim only" read as jargon to a newcomer, judge
#: 3): the web's CheckCardDetail NO_PROOF and mobile-review.js say the same.
NO_PROOF = "the agent says so; not checked"


def dialog_file(dialog) -> str:
    """The file a permission prompt asks about ("Edit file", "Create file":
    the path is the dialog's detail), or "" — never for a command."""
    d = dialog or {}
    if d.get("command") or not re.search(
        r"\bfile\b", str(d.get("heading") or ""), re.I
    ):
        return ""
    return str(d.get("detail") or "").strip()


def _one_line(text, limit: int = 240) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip() + "…"


def _first(*cands, limit: int = 240) -> str:
    """The first non-empty candidate, as one line."""
    for c in cands:
        line = _one_line(c, limit)
        if line:
            return line
    return ""


def _named(*cands, limit: int = 240) -> str:
    """The first candidate that can be said whole, or by its first sentence
    (or clause up to a ";") when it is too long: never a sentence chopped
    with "…" (Needs you cuts nothing, laptop L7; the whole text is the
    card's body)."""
    for c in cands:
        s = re.sub(r"\s+", " ", str(c or "")).strip()
        if not s:
            continue
        if len(s) <= limit:
            return s
        first = re.split(r"(?<=[.!?;])\s+", s, maxsplit=1)[0].rstrip(";").strip()
        if first and first != s and len(first) <= limit:
            return first
    return ""


def _enc(part: str) -> str:
    return quote(str(part or ""), safe="")


def _num(value) -> float:
    """``value`` as a finite float, else 0.0 (a NaN or an infinity in a row
    would make the list's JSON unanswerable)."""
    try:
        out = float(value or 0.0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return out if math.isfinite(out) else 0.0


# A question asked in steps (claude's tabs: step 1, step 2, the review) is
# one card from its first step until it is sent: one id and one place in
# the list. title → {"sig", "gen", "since", "open"}.
_STEPS: Dict[str, dict] = {}
_STEPS_LOCK = threading.Lock()


def reset_steps() -> None:
    """Forget the questions in steps (tests)."""
    with _STEPS_LOCK:
        _STEPS.clear()


def _stepped_key(
    title: str, row: dict, dialog: Optional[dict], since: float
) -> Optional[tuple]:
    """``(key, since)`` for a question in steps, the same for each of its
    steps and its review: from the session, its steps' labels and the turn's
    prompt, numbered again each time the ask ended (Submit, Cancel, the agent
    moving on), so a NEW question with the same labels is a new card. None
    for any other ask."""
    steps = (dialog or {}).get("steps")
    if not isinstance(steps, list):
        return None
    labels = [
        str(s.get("label") or "")
        for s in steps
        if isinstance(s, dict) and not s.get("submit")
    ]
    if len(labels) < 2 and not any(
        isinstance(s, dict) and s.get("submit") for s in steps
    ):
        return None
    turn = str(
        row.get("last_prompt_full") or row.get("last_prompt") or row.get("task") or ""
    )
    sig = hashlib.sha1(
        ("\x1f".join(labels) + "\x1e" + turn).encode("utf-8")
    ).hexdigest()[:12]
    with _STEPS_LOCK:
        m = _STEPS.get(title)
        if not (m and m["open"] and m["sig"] == sig):
            m = {
                "sig": sig,
                "gen": (m["gen"] + 1) if m else 0,
                "since": since,
                "open": True,
            }
            _STEPS[title] = m
        return "ask:%s~steps:%s~%d" % (title, sig, m["gen"]), m["since"]


def _asks_in_steps(row: dict) -> bool:
    asking = row.get("asking") if isinstance(row.get("asking"), dict) else {}
    dialog = asking.get("dialog") if isinstance(asking.get("dialog"), dict) else {}
    return str(row.get("activity") or "") == "clarify" and isinstance(
        dialog.get("steps"), list
    )


def _steps_seen(rows: Iterable[dict]) -> None:
    """A session that no longer asks a question in steps: its last one ended
    (sent, cancelled, or the agent moved on). Read off the row itself, never
    off which cards this build made."""
    with _STEPS_LOCK:
        for r in rows:
            t = str((r or {}).get("title") or "")
            if t in _STEPS and not _asks_in_steps(r):
                _STEPS[t]["open"] = False


def _card_id(kind: str, key: str) -> str:
    """Stable, URL-safe: the kind and a hash of what the ask is."""
    return "%s-%s" % (kind, hashlib.sha1(key.encode("utf-8")).hexdigest()[:12])


def _diff(row: Optional[dict]) -> dict:
    ds = (row or {}).get("diff_stat")
    if not isinstance(ds, dict):
        return {}
    return {
        "files": int(ds.get("files") or 0),
        "added": int(ds.get("additions") or 0),
        "removed": int(ds.get("deletions") or 0),
    }


def _diff_words(d: dict) -> str:
    if not d or not (d.get("files") or d.get("added") or d.get("removed")):
        return ""
    n = int(d.get("files") or 0)
    return "%d %s · +%d −%d" % (
        n,
        "file" if n == 1 else "files",
        int(d.get("added") or 0),
        int(d.get("removed") or 0),
    )


def _report(row: Optional[dict]) -> str:
    rep = (row or {}).get("last_report")
    return str(rep.get("summary") or "") if isinstance(rep, dict) else ""


def _send(title: str, text: str, *, if_note: bool = False) -> dict:
    """Words to the agent through its prompt queue (POST /revive-send: brought
    back first when it is down, typed once it is idle at its prompt)."""
    return {
        "method": "POST",
        "path": "/api/instances/%s/revive-send" % _enc(title),
        "json": {"text": text},
        "if_note": if_note,
    }


def _post(path: str, body: Optional[dict] = None, *, if_note: bool = False) -> dict:
    return {"method": "POST", "path": path, "json": body or {}, "if_note": if_note}


def _local(what: str) -> dict:
    """Handled by the decisions route itself (``dismiss``: off the list)."""
    return {"method": "LOCAL", "path": what, "json": {}, "if_note": False}


def _open(title: str) -> dict:
    """Nothing on the server: the client opens the session."""
    return {"method": "OPEN", "path": title, "json": {}, "if_note": False}


def _btn(label: str, effect: str, op: str, **extra) -> dict:
    out = {"label": label, "effect": effect, "op": op}
    out.update(extra)
    return out


def _yes(label: str, effect: str, op: str = "yes", *, outward=False, careful=False):
    return _btn(label, effect, op, outward=bool(outward), careful=bool(careful))


def _no(label: str, effect: str, op: str = "no", *, note=False):
    return _btn(label, effect, op, note_required=bool(note))


def _yes_keys(kind: str, yes: dict) -> dict:
    """``yes`` with its key rule from :data:`YES_KEYS`. A kind nobody named
    gets no key at all (``careful``): the cautious reading of a new kind."""
    rule = YES_KEYS.get(kind, "careful")
    out = dict(yes)
    out["outward"] = bool(out.get("outward")) or rule == "outward"
    out["careful"] = bool(out.get("careful")) or rule == "careful"
    return out


# --------------------------------------------------------------------------- #
# The note rule (SPEC §6.3, OD-5)
# --------------------------------------------------------------------------- #
#: MindFlock's own questions: nobody would read a note, so their No is one
#: click on every surface (switch account, move a session, bring it back,
#: leave a failed scheduled run, leave a helper that holds too much memory,
#: leave an agent closed, leave a session stopped at its budget). :func:`_card` clears ``note_required`` on these
#: kinds whatever their builder said.
OWN_ASKS = frozenset(
    {
        "account",
        "move",
        "bring_back",
        "scheduled_failure",
        "memory",
        "agent_closed",
        "sign_in",
        "couldnt_start",
        "budget",
        "overlap",
        # MindFlock's own question (core.setup_trust): Don't run is one click.
        "setup",
        # MindFlock's own question (core.projects): Let's change it… only
        # opens the finish line; nobody reads a note.
        "finish_line",
        # MindFlock's own question (core.send_outcome): It arrived is one
        # click; nobody reads a note.
        "unsent",
    }
)

#: What a card says when nothing is known to wait with it (w150 contract):
#: every card carries ``if_no_answer``; core.projects words the longer one.
IF_NO_ANSWER = "Nothing happens, it waits."

#: What the 400 ``note_required`` says, by kind: who reads the note and what
#: comes of it. ``{who}`` is the session (else "the agent").
_NOTE_ASKS = {
    "permission": "Say why not: {who} reads your note and carries on without it",
    "question": "Say why not: {who} reads your note",
    "failed_stop": "Say why you stop the route here: {who} reads your note",
    "paused": "Say why it should wait: {who} reads your note, and the route stays paused",
    "plan": "Say what should change: {who} plans again with your note",
    "ship": "Say what should change first: {who} reads your note. Nothing ships",
    "ready_for_pr": "Say what should change first: {who} reads your note",
    "finished": "Say what should change first: {who} reads your note",
    "followup": "Say what didn't work: {who} reads your note",
    "approval": "Say why it isn't needed: your note is kept with the to-do it closes",
}
_NOTE_ASK = "Say why: {who} reads your note and fixes it"


def note_refusal(card: dict) -> str:
    """The readable line of the 400 a No without a note gets on ``card``
    (``POST /api/decisions/{id}/no``): what to write and who reads it."""
    who = str(((card.get("session") or {}).get("title")) or "") or "the agent"
    kind = str(card.get("kind") or "")
    return _NOTE_ASKS.get(kind, _NOTE_ASK).format(who=who)


def _details(
    row: Optional[dict], extra: Iterable[Tuple[str, str]] = ()
) -> Optional[dict]:
    """The Details fold: repo, branch, route, device, ticket."""
    lines: List[str] = []
    if row:
        repo = str(row.get("repo") or "").rstrip("/\\")
        if repo and not row.get("general"):
            lines.append("Repo: " + (os.path.basename(repo) or repo))
        if row.get("branch") and not row.get("general"):
            lines.append("Branch: " + str(row["branch"]))
        fl = row.get("flight") if isinstance(row.get("flight"), dict) else None
        if fl and fl.get("plan_name"):
            lines.append("Route: " + str(fl["plan_name"]))
        if row.get("device"):
            lines.append("Computer: " + str(row["device"]))
        run = row.get("run") if isinstance(row.get("run"), dict) else None
        if run and run.get("name"):
            lines.append("Team run: " + str(run["name"]))
    for label, value in extra:
        if value:
            lines.append("%s: %s" % (label, value))
    if not lines:
        return None
    return {"id": "details", "title": "Details", "body": "\n".join(lines)}


# --------------------------------------------------------------------------- #
# The session block
# --------------------------------------------------------------------------- #
_LOGO_DIRS = (
    Path(__file__).resolve().parents[1] / "static" / "agents",
    Path(__file__).resolve().parents[3] / "frontend" / "public" / "agents",
)
_LOGO_CACHE: Dict[str, Optional[str]] = {}


def agent_logo(agent: str) -> Optional[str]:
    """The served URL of ``agent``'s own logo (SPEC §4.6): the provider's
    ``logo`` key, else ``<id>.svg`` / ``<id>.png`` in the agents folder; None
    = no file (the client draws the grey monogram)."""
    agent = str(agent or "").strip()
    if not agent:
        return None
    if agent in _LOGO_CACHE:
        return _LOGO_CACHE[agent]
    names: List[str] = []
    try:
        from backend import providers as _providers

        prov = _providers.get(agent)
        cfg = getattr(prov, "config", None)
        named = str(getattr(prov, "logo", "") or getattr(cfg, "logo", "") or "")
        if named:
            names.append(os.path.basename(named))
    except Exception:  # noqa: BLE001
        pass
    names += [agent + ".svg", agent + ".png"]
    url = None
    for name in names:
        if any((d / name).is_file() for d in _LOGO_DIRS):
            url = "/agents/" + quote(name)
            break
    if len(_LOGO_CACHE) < 256:
        _LOGO_CACHE[agent] = url
    return url


def _agent_of(row: dict) -> str:
    name = str(row.get("provider") or "").strip()
    if name:
        return name
    prog = str(row.get("program") or "").strip()
    if not prog:
        return ""
    try:
        from backend import providers as _providers

        return str(_providers.resolve(prog).name)
    except Exception:  # noqa: BLE001
        return prog.split()[0]


def _lineage(title: str, by_title: Dict[str, dict]) -> str:
    """``title``'s identity across devices and accounts (its row's
    ``lineage_id``, SPEC §13.1): a card follows the session when it moves.
    The title when the row has none (a session that is gone)."""
    return str((by_title.get(title) or {}).get("lineage_id") or "") or title


def _session(title: str, by_title: Dict[str, dict]) -> Optional[dict]:
    if not title:
        return None
    row = by_title.get(title) or {}
    agent = _agent_of(row) if row else ""
    out = {
        "title": title,
        "lineage_id": _lineage(title, by_title),
        "agent": agent,
        "agent_logo": agent_logo(agent),
        "device": str(row.get("device") or ""),
    }
    parent = str(row.get("parent") or "")
    if parent:
        out["lead"] = parent
    return out


# --------------------------------------------------------------------------- #
# What a dialog asks, in words anyone reads
# --------------------------------------------------------------------------- #
def dialog_want(dialog: Optional[dict]) -> str:
    """ "Wants to run a command", "Wants to change a file"…"""
    if not dialog:
        return "Wants your permission"
    q = ("%s %s" % (dialog.get("heading") or "", dialog.get("question") or "")).lower()
    if re.search(r"\btrust\b", q):
        return "Wants your OK to work in this folder"
    # A command is a command, whatever its description says ("Write the
    # invoices to a CSV file" is a Bash command, not a file edit; walk F11).
    # No edit, write or create prompt carries one (tests/unit/data/dialogs).
    heading = str(dialog.get("heading") or "").lower()
    if dialog.get("command") or re.search(r"\b(bash|shell)\b|\bcommand\b", heading):
        return "Wants to run a command"
    if re.search(
        r"\b(edit|make this edit|write|overwrite|modify|apply (this|the) (patch|change))",
        q,
    ):
        return "Wants to change a file"
    if re.search(r"\bcreate\b", q):
        return "Wants to create a file"
    if re.search(r"\b(fetch|web ?search|url|website|browse)\b", q):
        return "Wants to look something up on the web"
    if re.search(r"\b(delete|remove)\b", q):
        return "Wants to delete something"
    if dialog.get("command"):
        return "Wants to run a command"
    return "Wants your permission"


# --------------------------------------------------------------------------- #
# One card per source
# --------------------------------------------------------------------------- #
class _Ctx:
    """What every card builder reads."""

    def __init__(
        self,
        by_title: Dict[str, dict],
        flights: Dict[str, dict],
        autopilot: Dict[str, dict],
        words: str,
        now: float,
        carry: Optional[dict] = None,
    ) -> None:
        self.by_title = by_title
        self.flights = flights
        self.autopilot = autopilot
        self.words = words if words in WORD_SETS else DEFAULT_WORDS
        self.now = now
        #: core.carry's snapshot: the rules, the chips, each session's
        #: project and changed files (None: 0.24's reading, nothing set).
        self.carry = carry
        #: Each check card's session's latest route, finished ones too
        #: (:func:`route_checks` reads its checks off it).
        self.routes: Dict[str, dict] = {}
        #: Your answers, as core.needs_you ``answers`` keeps them: a finished
        #: turn that ended at your No says so (:func:`_stopped_at_no`). A
        #: list, or a reader called the first time a card needs them.
        self.answers_src: object = ()
        self._answers: Optional[List[dict]] = None

    def answers(self) -> List[dict]:
        """:attr:`answers_src`, read once (never fails the list)."""
        if self._answers is None:
            src = self.answers_src
            try:
                got = src() if callable(src) else src
                self._answers = [a for a in got or () if isinstance(a, dict)]
            except Exception:  # noqa: BLE001 — the cards read as they did
                self._answers = []
        return self._answers


def _card(
    ctx: _Ctx,
    kind: str,
    key: str,
    title: str,
    since: float,
    headline: str,
    band: str,
    *,
    yes: Optional[dict],
    no: Optional[dict],
    acts: Dict[str, List[dict]],
    look_at: Optional[dict] = None,
    folds: Iterable[Optional[dict]] = (),
    extras: Iterable[dict] = (),
    subject: str = "",
    **more,
) -> dict:
    out = {
        "id": _card_id(kind, key),
        "kind": kind,
        "glyph": GLYPHS.get(kind, "k-question"),
        "band": band,
        "session": _session(title, ctx.by_title),
        "subject": subject or title,
        "since": float(since or 0.0),
        "age_text": age_text(since, ctx.now),
        "headline": headline,
        "look_at": look_at if look_at and look_at.get("text") else None,
        "folds": [f for f in folds if f],
        "yes": yes,
        "no": no,
        "extras": list(extras),
        "_acts": acts,
        # What it is about (core.needs_you ``ref_of``); internal, like _acts.
        "_key": key,
    }
    out.update(more)
    if yes is not None:
        out["yes"] = _yes_keys(kind, yes)
    if no is not None and kind in OWN_ASKS:
        # MindFlock's own question: two one-click answers [OD-5].
        out["no"] = dict(no, note_required=False)
    return out


#: What a choice card says when it has no answers to press (SPEC §6.5): the
#: question asks several things at once (its tabs and boxes are answered in
#: the session, as on the desktop), or its answers could not be read.
CHOICE_SEVERAL = "It asks several things at once. Answer them in the session."
CHOICE_UNREAD = "MindFlock couldn't read its answers. Answer it in the session."
#: The same for a permission whose buttons could not be read.
PROMPT_UNREAD = "MindFlock couldn't read its buttons. Answer it in the session."
#: The headline of a prompt that could not be read at all (its screen's last
#: line is not its question).
UNREAD_HEADLINE = "It asks you something on its screen"
#: The headline of a prompt not read yet that its agent's own hook named a
#: permission (Claude's and Codex's ``PermissionRequest``): the first second
#: of a permission, before its screen is read, says what it is.
PERMISSION_UNREAD_HEADLINE = "Wants your permission"


def _hook_says_permission(row: dict) -> bool:
    """Whether ``row``'s agent said, through its activity hook, that it asks
    for a permission: its marker's last event is ``PermissionRequest``
    (core.agent_state ``_ask_grace`` reads the same). Never raises."""
    try:
        from backend.providers import activity_markers as _am
        from backend.session import tmux as _tmux

        name = str(row.get("tmux_name") or "") or _tmux.to_mindflock_tmux_name(
            str(row.get("title") or "")
        )
        with open(_am.marker_path(name), encoding="utf-8") as fh:
            return (json.load(fh) or {}).get("ev") == "PermissionRequest"
    except Exception:  # noqa: BLE001 — unknown: the cautious headline
        return False


#: The most characters of a question in a headline: past this it is still
#: whole (a question a person decides on is never cut), this only stops a
#: runaway screen read.
HEADLINE_MAX = 2000
#: A command up to this long is said in the headline too; a longer one only
#: in its own block below, whole.
COMMAND_IN_HEADLINE = 80
#: Answers that take words, not a press ("Type something", "Chat about this").
_WORDS_KINDS = ("text", "chat")


def _numbered_choice(dialog: Optional[dict]) -> bool:
    """A parsed prompt whose answers are a numbered list with no plain Yes /
    No pair (another CLI's "1. … 2. … 3. …"): a choice, not a permission."""
    if not (isinstance(dialog, dict) and dialog.get("parsed")):
        return False
    if isinstance(dialog.get("plan"), dict):
        return False  # a plan waiting for a go (core.plan_card)
    opts = [o for o in dialog.get("options") or [] if isinstance(o, dict)]
    kinds = {o.get("kind") for o in opts}
    return len(opts) >= 2 and not ({"yes", "no"} <= kinds)


def _select_stage(dialog: dict) -> str:
    """``single`` / ``multi`` / ``review`` — the frontend's ``selectStage``
    (lib/askSelect.ts), so the phone and the desktop offer the same rows."""
    steps = dialog.get("steps") if isinstance(dialog.get("steps"), list) else []
    step = dialog.get("step")
    if isinstance(step, int) and 0 <= step < len(steps):
        if isinstance(steps[step], dict) and steps[step].get("submit"):
            return "review"
    if dialog.get("review"):
        return "review"
    return "multi" if dialog.get("multi") else "single"


def _choice_card(
    ctx: _Ctx,
    key: str,
    title: str,
    since: float,
    question: str,
    dialog: Optional[dict],
    options: List[dict],
    press: Callable[[dict], dict],
    acts: Dict[str, List[dict]],
    details: Optional[dict],
) -> dict:
    """A choice (SPEC §6.5): its answers as rows 1–n, the same answers the
    desktop card offers. A question that asks several things at once, or
    whose answers could not be read, says so on the card (``why``)."""
    parsed = bool(isinstance(dialog, dict) and dialog.get("parsed") and options)
    stage = _select_stage(dialog) if parsed else "single"
    why = ""
    rows: List[dict] = []
    if not parsed:
        why = CHOICE_UNREAD
    elif stage != "single":
        why = CHOICE_SEVERAL
    else:
        rows = [o for o in options if o.get("kind") not in _WORDS_KINDS]
        if not rows:
            why = CHOICE_UNREAD
    words = any(o.get("kind") in _WORDS_KINDS for o in options)
    choice_opts = []
    for i, o in enumerate(rows[:9]):
        op = "pick_%d" % (i + 1)
        acts[op] = [press(o)]
        opt = {"key": str(i + 1), "label": str(o["label"]), "op": op}
        # Its one-line explanation ("what the API already uses"), when the
        # prompt has one: the phone shows it under the answer, as the
        # desktop does (newcomer judge 5, finding 10).
        desc = " ".join(str(o.get("desc") or "").split())
        if desc:
            opt["desc"] = desc
        choice_opts.append(opt)
    choice = {"options": choice_opts, "more": len(rows) > 5 or words or not rows}
    more: Dict[str, object] = {"why": why} if why else {}
    if not parsed:
        more["unreadable"] = True
    return _card(
        ctx,
        "choice",
        key,
        title,
        since,
        # Whole: a question a person decides on is never cut (the list
        # row's few words are cut there, core.needs_you short_of).
        _first(question, "It asks you to choose", limit=HEADLINE_MAX),
        "blocked",
        yes=None,
        no=None,
        acts=acts,
        folds=[details],
        extras=[{"label": "Open session", "op": "open"}],
        choice=choice,
        **more,
    )


def _prompt_card(ctx: _Ctx, w: dict) -> dict:
    """A dialog: a permission, a choice, or one MindFlock could not read."""
    title = str(w.get("title") or "")
    row = ctx.by_title.get(title) or {}
    asking = row.get("asking") if isinstance(row.get("asking"), dict) else {}
    dialog = asking.get("dialog") if isinstance(asking.get("dialog"), dict) else None
    seq = asking.get("seq")
    since = _num(asking.get("ts")) or _num(w.get("since"))
    ident = (
        "#%s" % seq
        if seq is not None
        else "@%s" % (asking.get("dialog_id") or (dialog or {}).get("id") or since)
    )
    key = "ask:%s%s" % (title, ident)
    stepped = _stepped_key(title, row, dialog, since)
    if stepped is not None:
        key, since = stepped
    open_x = {"label": "Open session", "op": "open"}
    acts: Dict[str, List[dict]] = {"open": [_open(title)]}
    question = str((dialog or {}).get("question") or asking.get("text") or "")
    details = _details(row)
    pin = {"by": "user"}
    if (dialog or {}).get("id") or asking.get("dialog_id"):
        pin["dialog_id"] = (dialog or {}).get("id") or asking.get("dialog_id")
    if seq is not None:
        pin["seq"] = seq
    answer = "/api/instances/%s/answer" % _enc(title)

    def press(opt: dict) -> dict:
        keys = opt.get("keys") or [opt.get("key")]
        return _post(answer, dict(pin, keys=[str(k) for k in keys]))

    options = list((dialog or {}).get("options") or [])
    select = bool(asking.get("select") or (dialog and dialog.get("kind") == "select"))
    if select or _numbered_choice(dialog):
        # A choice: its answers as rows. A question-tool prompt's answers
        # are read off the screen with their colours (GET /dialog's reader,
        # :func:`read_prompts`); a numbered prompt with no plain Yes / No
        # carries its own.
        return _choice_card(
            ctx, key, title, since, question, dialog, options, press, acts, details
        )
    if dialog and dialog.get("parsed") and isinstance(dialog.get("plan"), dict):
        # A plan waiting for a go: the plan on the card, and buttons that
        # name the choice they press (core.plan_card).
        from backend.web.core import plan_card as _plan_card

        return _plan_card.card(
            ctx,
            key=key,
            title=title,
            since=since,
            dialog=dialog,
            press=press,
            acts=acts,
            details=details,
        )
    want = dialog_want(dialog or {"question": question})
    # The command the agent asked for: never MindFlock's own slot in front.
    command = _ab.real_command((dialog or {}).get("command"))
    # A short command reads in the headline; a long one is only below, whole
    # (look_at), never cut in the headline.
    short_cmd = command and len(_one_line(command, 10_000)) <= COMMAND_IN_HEADLINE
    headline = want + (
        ": " + _one_line(command, COMMAND_IN_HEADLINE) if short_cmd else ""
    )
    if not command and question:
        headline = _first(question, limit=HEADLINE_MAX)
    # An edit names its file, a folder to trust its folder, never the
    # prompt's own "Edit file — …. Do you want to make this edit to …?" (the
    # block below shows the change).
    what = (_ab.model(dialog).get("what") or {}) if dialog else {}
    named = what.get("file") or what.get("folder") or ""
    if named and not command:
        headline = want + ": " + _one_line(str(named), HEADLINE_MAX)
    yes_w, no_w = _words("permission", ctx.words)
    yes_opt = next((o for o in options if o.get("kind") == "yes"), None)
    no_opt = next((o for o in options if o.get("kind") == "no"), None)
    always = next((o for o in options if o.get("kind") == "always"), None)
    extras = []
    if always:
        # "Allow for this session" when the grant lasts only the session
        # (core.prompt_truth: the words say what the option does).
        acts["allow_always"] = [press(always)]
        a_label, a_effect = _truth.always_words(always)
        extras.append({"label": a_label, "op": "allow_always", "effect": a_effect})
    extras.append(open_x)
    path = dialog_file(dialog)
    look = (
        {"text": command, "kind": "command"}
        if command
        else (
            {"text": path, "kind": "file"}
            if path
            else ({"text": question} if question else None)
        )
    )
    if not (dialog and dialog.get("parsed") and yes_opt and no_opt):
        # Unread (or no plain Yes / No): the answer is in the session (the
        # web card shows its terminal). What was read off the screen is a
        # guess: the headline says what is known.
        if not (dialog and dialog.get("parsed")):
            headline = (
                PERMISSION_UNREAD_HEADLINE
                if _hook_says_permission(row)
                else UNREAD_HEADLINE
            )
        return _card(
            ctx,
            "permission",
            key,
            title,
            since,
            headline,
            "blocked",
            yes=None,
            no=None,
            acts=acts,
            look_at=look,
            folds=[details],
            extras=extras,
            unreadable=True,
            why=PROMPT_UNREAD,
        )
    acts["yes"] = [press(yes_opt)]
    acts["no"] = [press(no_opt), _send(title, NOTE, if_note=True)]
    # The command's key rule (answer_block.key_rule): a push takes Shift+Y,
    # a deploy or an rm no key at all, here and in the block's numbers.
    rule = _ab.key_rule(command)
    yes = _yes(
        yes_w,
        "Runs this one command" if command else "Answers Yes, this once",
        outward=rule == "outward",
        careful=rule == "careful",
    )
    no = _no(no_w, "Answers No and tells it why", note=True)
    if _truth.is_trust(dialog, yes_opt):
        # A folder-trust gate: its Yes lasts, its No may quit the agent.
        y_label, y_effect, n_label, n_effect, n_note = _truth.trust_words(
            yes_opt, no_opt
        )
        yes, no = _yes(y_label, y_effect), _no(n_label, n_effect, note=n_note)
        if not n_note:
            acts["no"] = [press(no_opt)]
    return _card(
        ctx,
        "permission",
        key,
        title,
        since,
        headline,
        "blocked",
        yes=yes,
        no=no,
        acts=acts,
        look_at=look,
        folds=[details],
        extras=extras,
    )


def _question_card(ctx: _Ctx, w: dict) -> dict:
    title = str(w.get("title") or "")
    row = ctx.by_title.get(title) or {}
    text = str(w.get("text") or "")
    since = _num(w.get("since"))
    send = "/api/instances/%s/send" % _enc(title)
    acts = {
        "yes": [_post(send, {"text": "Yes", "dialog_safe": True})],
        "no": [_post(send, {"text": "No. " + NOTE, "dialog_safe": True})],
        "dismiss": [_post("/api/instances/%s/asking/dismiss" % _enc(title))],
        "open": [_open(title)],
    }
    return _card(
        ctx,
        "question",
        "q:%s@%s" % (title, since),
        title,
        since,
        _first(text, "It asked you a question in its reply", limit=HEADLINE_MAX),
        "blocked",
        yes=_yes("Yes", "Sends “Yes”"),
        no=_no("No…", "Sends No and your why", note=True),
        acts=acts,
        folds=[_details(row)],
        extras=[
            {"label": "Stop asking", "op": "dismiss"},
            {"label": "Open session", "op": "open"},
        ],
    )


_LANE_YES = {"commit": "Commit", "push": "Push", "pr": "Open the PR", "merge": "Merge"}


def merged(row: Optional[dict]) -> bool:
    """Whether the session's work is merged: its work's ``merged`` when the
    row has work (core.work_open, the one fact), else its pull request's
    (judge 10, daily 7: "Already landed" on the card while the list said
    "Not merged yet")."""
    row = row or {}
    work = row.get("work") if isinstance(row.get("work"), dict) else {}
    if work.get("id"):
        from backend import words as _words

        return _words._work_merged(work)
    return bool(row.get("pr_merged"))


def _past_review(ctx: "_Ctx", c: dict) -> bool:
    """A check card about merged work: merged work is past review (wave
    1.28, the web's lib/pastReview and the phone's pastReview), so the list
    hands it out to no screen from the moment the row says merged, not when
    the slow scan closes it a minute later (the phone's strip said "3
    finished" over a list of 2). A card whose session is gone is kept."""
    title = str(c.get("session") or "")
    row = ctx.by_title.get(title)
    return bool(row and c.get("live", True) and merged(row))


def committed(row: Optional[dict]) -> bool:
    """The session's work is committed, nothing left uncommitted (its row's
    ``stage`` and ``diff_stat``): a Yes has nothing to commit (judge 10,
    daily 4: "Looks great: commit" on work the agent had committed itself)."""
    row = row or {}
    if str(row.get("stage") or "") not in ("committed", "pushed", "pr"):
        return False
    d = row.get("diff_stat") if isinstance(row.get("diff_stat"), dict) else {}
    left = d.get("uncommitted") if isinstance(d.get("uncommitted"), dict) else {}
    return not int(_num(left.get("files")))


def _lane_effect(lane: str, base: str, branch: str, done: bool = False) -> str:
    into = base or "its base branch"
    if done and lane in ("commit", "push", "pr", "merge"):
        # Already committed: the commit is not done again, the rest goes on.
        return {
            "commit": "Already committed" + (" on %s" % branch if branch else ""),
            "push": "Already committed; pushes it to origin",
            "pr": "Already committed; pushes it and opens a PR into %s" % into,
            "merge": "Already committed; pushes it, opens a PR into %s and "
            "merges it when checks pass" % into,
        }[lane]
    if lane == "commit":
        return "Commits the work" + (" on %s" % branch if branch else "")
    if lane == "push":
        return "Commits and pushes it to origin"
    if lane == "pr":
        return "Commits, pushes and opens a PR into %s" % into
    if lane == "merge":
        return "Commits, pushes, opens a PR into %s and merges it when checks pass" % (
            into
        )
    return "Marks it reviewed — nothing ships"


def _ship_card(ctx: _Ctx, w: dict) -> dict:
    """A ship you asked to see first: Yes takes it through the lane."""
    title = str(w.get("title") or "")
    row = ctx.by_title.get(title) or {}
    lane = str(w.get("lane") or "") or (
        "commit" if w.get("step") == "commit" else "push"
    )
    # A ship you asked to see first, in a repository with nowhere to push
    # (judge 7 daily 2): the card says it stops at commit, and its Yes
    # commits only, so the press does what the button said.
    gap = _gap.of_row(row) if lane in OUTWARD else None
    if gap:
        lane = "commit"
    p = w.get("preview") if isinstance(w.get("preview"), dict) else {}
    msg = str(p.get("commit_message") or p.get("pr_title") or "")
    base = str((ctx.autopilot.get(title) or {}).get("base") or "")
    d = {
        "files": int(p.get("files") or 0),
        "added": int(p.get("add") or 0),
        "removed": int(p.get("del") or 0),
    }
    folds = []
    if _diff_words(d):
        folds.append(
            {"id": "files", "title": "Files", "counts": _diff_words(d), "body": ""}
        )
    folds.append(_details(row))
    acts = {
        "yes": [_post("/api/instances/%s/ship-now" % _enc(title), {"lane": lane})],
        "no": [_send(title, "Hold off on shipping this. " + NOTE)],
        "open": [_open(title)],
    }
    verb = {"commit": "commit", "push": "push", "pr": "open a PR", "merge": "merge"}
    return _card(
        ctx,
        "ship",
        "ship:%s@%s" % (title, w.get("armed_at") or w.get("since") or ""),
        title,
        _num(w.get("since")),
        _first(
            _report(row),
            (
                ("Ready to %s: %s" % (verb.get(lane, "ship"), msg.splitlines()[0]))
                if msg
                else ""
            ),
            "Its work is ready to %s and waits for your go" % verb.get(lane, "ship"),
        ),
        "blocked",
        yes=_yes(
            _LANE_YES.get(lane, "Ship it"),
            (
                "%s. %s" % (gap["says"], _lane_effect(lane, base, ""))
                if gap
                else _lane_effect(lane, base, str(row.get("branch") or ""))
            ),
            outward=lane in OUTWARD,
        ),
        no=_no("Not yet…", "Holds; the agent gets your why", note=True),
        acts=acts,
        look_at={"text": "Commit message: " + msg.splitlines()[0]} if msg else None,
        folds=folds,
        extras=[{"label": "Open session", "op": "open"}],
        **({"gap": gap} if gap else {}),
    )


#: A team run's waiting kinds → (Yes label, its effect, the waiting action).
_TEAM_YES = {
    "stuck": ("Run it again", "Starts this piece again on its branch", "retry"),
    "blocked": ("Run it again", "Starts this piece again on its branch", "retry"),
    "ship_halted": ("Run it again", "Tries shipping this piece again", "retry"),
    "restart": ("Run it again", "Starts this piece again on its branch", "retry"),
    "failed": ("Run it again", "Starts this piece again on its branch", "retry"),
    "conflict": ("Run it again", "Tries the merge again", "retry"),
    "check_failed": (
        "Run the check again",
        "Runs the check on the merged branch",
        "retry_check",
    ),
    "lead_gone": (
        "Cancel the team run",
        "Nothing new starts or ships; sessions and branches stay",
        "cancel_group",
    ),
}
_TROUBLE_TEAM = frozenset(
    {"failed", "restart", "ship_halted", "check_failed", "conflict", "lead_gone"}
)


def _team_card(ctx: _Ctx, w: dict) -> dict:
    """A team run's own ask: its plan, its one PR, a budget, a stuck piece."""
    title = str(w.get("title") or "")
    row = ctx.by_title.get(title) or {}
    run = w.get("run") if isinstance(w.get("run"), dict) else {}
    rid, task = str(run.get("id") or ""), str(run.get("task") or "")
    name = str(run.get("name") or "")
    kind = str(w.get("kind") or "")
    rpath = "/api/runs/%s" % _enc(rid)
    tpath = "%s/tasks/%s" % (rpath, _enc(task))
    p = w.get("preview") if isinstance(w.get("preview"), dict) else {}
    acts: Dict[str, List[dict]] = {}
    extras: List[dict] = []
    folds: List[Optional[dict]] = []
    band = "trouble" if kind in _TROUBLE_TEAM else "blocked"
    reason = str(w.get("reason") or "")
    lead = title
    if kind == "plan":
        pieces = list(p.get("pieces") or [])
        yes_w, no_w = _words("plan", ctx.words)
        acts["yes"] = [_post(rpath + "/plan/approve")]
        acts["no"] = [_send(lead, "Change the plan: " + NOTE)] if lead else []
        folds.append(
            {
                "id": "plan",
                "title": "The plan",
                "counts": "%d %s"
                % (len(pieces), "piece" if len(pieces) == 1 else "pieces"),
                "body": "\n".join(
                    "%s — %s" % (x.get("title"), ", ".join(x.get("paths") or []))
                    for x in pieces
                ),
            }
        )
        paths = sorted({q for x in pieces for q in (x.get("paths") or [])})
        yes = _yes(
            yes_w,
            "Starts %d %s; each one changes only its own files"
            % (len(pieces), "worker" if len(pieces) == 1 else "workers")
            + (" (%d paths)" % len(paths) if paths else ""),
        )
        no = (
            _no(no_w, "The lead gets your note and plans again", note=True)
            if lead
            else None
        )
        headline = _first(reason, "Wants to start workers on a plan")
        cardkind = "plan"
    elif kind == "release":
        lane = str(p.get("lane") or "pr")
        merge = lane == "merge"
        local = bool(p.get("local_origin"))
        acts["yes"] = [_post(rpath + "/release", {"merge_when_green": merge})]
        acts["no"] = [_send(lead, "Not yet: " + NOTE)] if lead else []
        label = "Push" if (local or lane == "push") else "Open the PR"
        effect = (
            "Pushes the team run's branch; no PR is opened"
            if (local or lane == "push")
            else "Opens one PR into %s, title from the commits"
            % (p.get("base") or "its base")
            + ("; it merges once checks pass" if merge else "")
        )
        yes = _yes(label, effect, outward=True)
        no = _no("Not yet…", "The lead gets your why", note=True) if lead else None
        headline = _first(reason, "One pull request is ready to open for the team run")
        cardkind = "ready_for_pr"
    elif kind == "budget":
        # The row says "<run> hit $5.00": the budget it hit.
        hit = re.search(r"\$([0-9]+(?:\.[0-9]+)?)", reason)
        budget = _num(p.get("budget_usd")) or (_num(hit.group(1)) if hit else 0.0)
        acts["yes"] = (
            [_post(rpath + "/resume", {"budget_usd": round(budget * 2, 2)})]
            if budget
            else [_post(rpath + "/resume")]
        )
        acts["no"] = [_post(rpath + "/cancel")]
        yes = _yes(
            "Raise the budget",
            (
                "Resumes the run with a $%.2f budget" % (budget * 2)
                if budget
                else "Resumes the run"
            ),
            careful=SPENDS_MONEY == "careful",
        )
        no = _no("Stop the run", "Cancels the team run; sessions and branches stay")
        headline = _first(reason, "The team run's budget is used up")
        cardkind = "team_step"
        band = "trouble"
    else:
        label, effect, action = _TEAM_YES.get(kind, ("", "", ""))
        if action == "retry" and rid and task:
            acts["yes"] = [_post(tpath + "/retry", {"fresh": False})]
            acts["retry_fresh"] = [_post(tpath + "/retry", {"fresh": True})]
            extras.append(
                {"label": "Run it again on a fresh branch", "op": "retry_fresh"}
            )
        elif action == "retry_check" and rid:
            acts["yes"] = [_post(rpath + "/check")]
        elif action == "cancel_group" and rid:
            acts["yes"] = [_post(rpath + "/cancel")]
        # Shipping a halted piece again pushes: outward (SPEC §6.3).
        yes = (
            _yes(label, effect, outward=kind == "ship_halted")
            if acts.get("yes")
            else None
        )
        if rid and task and kind != "lead_gone":
            acts["no"] = [_post(tpath + "/skip")]
            no = _no("Skip it", "Skips this piece; the rest of the run goes on")
        else:
            no = None
        headline = _first(reason, w.get("text"), "A team run needs your call")
        cardkind = "team_step"
    if title:
        acts["open"] = [_open(title)]
        extras.append({"label": "Open session", "op": "open"})
    folds.append(_details(row, [("Team run", name)] if not row else []))
    return _card(
        ctx,
        cardkind,
        "run:%s@%s" % (w.get("key") or kind, w.get("since") or ""),
        title,
        _num(w.get("since")),
        headline,
        band,
        yes=yes,
        no=no,
        acts=acts,
        folds=folds,
        extras=extras,
        subject=title or (name and "“%s”" % name) or "the team run",
    )


#: Route stops that write somewhere off this computer when they run (the
#: step kinds whose ``risk`` is ``remote`` in core.flights STEP_KINDS).
_REMOTE_STEPS = frozenset({"ship", "ticket"})


def _step_outward(step: dict) -> bool:
    """Running ``step`` sends work out: a Ship stop that pushes or further (a
    Ship stop with no lane saved pushes, flights' default), a Ticket stop."""
    lane = _ship_step_lane(step)
    if lane:
        return lane in OUTWARD
    return str(step.get("kind") or "") in _REMOTE_STEPS


def _ship_step_lane(step: dict) -> str:
    cfg = step.get("config") if isinstance(step.get("config"), dict) else {}
    return str(cfg.get("lane") or "") if step.get("kind") == "ship" else ""


def _next_step(flight: dict) -> Optional[dict]:
    steps = flight.get("steps") or []
    i = int(flight.get("cursor") or 0) + 1
    return steps[i] if 0 <= i < len(steps) else None


def _cur_step(flight: dict) -> Optional[dict]:
    steps = flight.get("steps") or []
    i = int(flight.get("cursor") or 0)
    return steps[i] if 0 <= i < len(steps) else None


def _goes_on(flight: Optional[dict]) -> str:
    nxt = _next_step(flight or {}) if flight else None
    if nxt and nxt.get("title"):
        return "Goes on to “%s”" % nxt["title"]
    return "The route moves on" if flight else "The route moves on"


def _heading_like(item: str) -> bool:
    """A "How to check" item that is a document's heading, not a step a
    person does: a ``#`` heading, a line ending in ``:``, or one bare word
    ("Install", "Run", "Deploy" — judge 4, daily 4)."""
    s = item.strip()
    if not s or s.startswith("#") or s.endswith(":"):
        return True
    return len(s.split()) < 2


def _stop_card(ctx: _Ctx, w: dict) -> dict:
    """A route stop parked on you (look it over, or a Verify stop).

    It leads with what the stop asks (its name, "Look over the new guide");
    the words that came with it (the stop's note, the agent's) are its Look
    at line, under it. A failed stop, whose sentence names the stop, leads
    with that sentence. "How to check" lists only steps: a document's
    headings are not steps."""
    fw = w.get("flight") if isinstance(w.get("flight"), dict) else {}
    fid, sid = str(fw.get("id") or ""), str(fw.get("step") or "")
    flight = ctx.flights.get(fid)
    title = str(w.get("title") or "")
    row = ctx.by_title.get(title) or {}
    spath = "/api/flights/%s/steps/%s" % (_enc(fid), _enc(sid))
    items = [str(i) for i in fw.get("items") or [] if i and not _heading_like(str(i))]
    verify = fw.get("kind") == "verify"
    text = str(w.get("text") or w.get("reason") or "")
    step_title = str(fw.get("step_title") or "").strip()
    said = ""
    if not verify and step_title and step_title.lower() not in text.lower():
        headline, said = step_title, text.strip()
    else:
        headline = _first(text, step_title, "A stop waits for you")
    acts: Dict[str, List[dict]] = {
        "skip": [_post(spath + "/skip")],
        "open": [_open(title)] if title else [],
    }
    acts["yes"] = [_post(spath + "/done")]
    folds = []
    if items:
        folds.append(
            {
                "id": "how",
                "title": "How to check",
                "counts": str(len(items)),
                "body": "\n".join(items),
            }
        )
    folds.append(
        _details(row, [("Route", fw.get("plan_name") or "")] if not row else [])
    )
    if verify:
        plan = str(
            (
                (row.get("verify") or {}) if isinstance(row.get("verify"), dict) else {}
            ).get("plan")
            or ""
        )
        if plan:
            acts["no"] = [
                _post(
                    "/api/test-plans/%s/confirm" % _enc(plan),
                    {"verified": False, "note": NOTE},
                )
            ]
            no = _no(
                "Not verified…", "The agent fixes it; Verify runs again", note=True
            )
        else:
            acts["no"] = [_send(title, "Not verified: " + NOTE)] if title else []
            no = (
                _no("Not verified…", "The agent gets your why and fixes it", note=True)
                if title
                else None
            )
        yes = _yes("Verified", _goes_on(flight))
        kind = "verify_stop"
    else:
        yes_w, no_w = _words("stop", ctx.words)
        yes = _yes(yes_w, _goes_on(flight))
        if title:
            acts["no"] = [_send(title, "Not quite: " + NOTE)]
            no = _no(no_w, "The agent gets your why and fixes it", note=True)
        else:
            no = None
        kind = "stop"
    extras = [{"label": "Skip this stop", "op": "skip"}]
    if title:
        extras.append({"label": "Open session", "op": "open"})
    return _card(
        ctx,
        kind,
        "stop:%s:%s" % (fid, sid),
        title,
        _num(w.get("since")),
        headline,
        "blocked",
        yes=yes,
        no=no,
        acts=acts,
        look_at={"text": said} if said else ({"text": items[0]} if items else None),
        folds=folds,
        extras=extras,
        subject=title or str(fw.get("plan_name") or ""),
    )


def _paused_card(ctx: _Ctx, flight: dict) -> Optional[dict]:
    """A route paused at your halt point, before a stop."""
    step = _cur_step(flight)
    if not step:
        return None
    fid, sid = str(flight.get("id") or ""), str(step.get("id") or "")
    title = str(flight.get("session") or "")
    row = ctx.by_title.get(title) or {}
    lane = _ship_step_lane(step)
    stitle = str(step.get("title") or "the next stop")
    yes_w, no_w = _words("paused", ctx.words)
    if lane:
        effect = _lane_effect(lane, "", str(row.get("branch") or ""))
    else:
        effect = "Runs “%s”" % stitle
    # A skip keeps the route paused; it carries on only when a stop is left
    # ahead that is not a halt point of its own. Skipping the last stop
    # finishes the route, and a Carry on after it was refused ("this route
    # has already finished") although the skip worked (judge 10 daily 2).
    after = _after_skip(flight, sid)
    skip = [_post("/api/flights/%s/steps/%s/skip" % (_enc(fid), _enc(sid)))]
    if after is not None and not after.get("halt"):
        skip.append(_post("/api/flights/%s/resume" % _enc(fid)))
    acts: Dict[str, List[dict]] = {
        "yes": [_post("/api/flights/%s/resume" % _enc(fid))],
        "skip": skip,
    }
    if title:
        acts["no"] = [_send(title, "Wait before “%s”: %s" % (stitle, NOTE))]
        acts["open"] = [_open(title)]
    ss = (flight.get("step_states") or {}).get(sid) or {}
    # A stop that pushes, in a repository with nowhere to push (judge 7
    # daily 2): Carry on would only fail. Skip this stop is the Yes, and the
    # card says how to add a remote.
    gap = _gap.of_row(row) if lane in OUTWARD else None
    skipped = _skip_said(stitle, after)
    if gap:
        yes = _yes(
            "Skip this stop",
            "%s: “%s” can't run. %s; nothing is pushed"
            % (gap["why"], stitle, _skip_goes(after)),
        )
        acts["yes"] = acts["skip"]
        extras = [{"label": "Open session", "op": "open"}] if title else []
        look = {"text": gap["how"]}
    else:
        yes = _yes(yes_w, effect, outward=_step_outward(step))
        extras = [{"label": "Skip this stop", "op": "skip"}] + (
            [{"label": "Open session", "op": "open"}] if title else []
        )
        look = None
    return _card(
        ctx,
        "paused",
        "pause:%s:%s" % (fid, sid),
        title,
        _num(ss.get("since")) or _num(flight.get("updated")),
        # "your halt point" read as jargon to a newcomer (judge 3): say who
        # put the stop there.
        "Paused before “%s”: you asked it to stop there" % stitle,
        "blocked",
        yes=yes,
        no=(
            _no(no_w, "Stays paused; the agent gets your why", note=True)
            if title
            else None
        ),
        acts=acts,
        look_at=look,
        folds=[_details(row, [("Route", flight.get("plan_name") or "")])],
        extras=extras,
        subject=title or str(flight.get("plan_name") or ""),
        # What a skip did, said after it worked (routes/decisions ``said``).
        _said={"skip": skipped, **({"yes": skipped} if gap else {})},
        **({"gap": gap} if gap else {}),
    )


def _after_skip(flight: dict, sid: str) -> Optional[dict]:
    """The stop a skip of ``sid`` moves the route to: the first one after it
    that is not done or skipped yet (None: the skip finishes the route)."""
    steps = flight.get("steps") or []
    states = flight.get("step_states") or {}
    i = next((k for k, s in enumerate(steps) if s.get("id") == sid), -1)
    if i < 0:
        return None
    for s in steps[i + 1 :]:
        st = (states.get(s.get("id")) or {}).get("state")
        if st not in ("done", "skipped"):
            return s
    return None


def _skip_goes(after: Optional[dict]) -> str:
    """What a skip does next, for the button's small print."""
    if after is None:
        return "Skips it; the route finishes"
    if after.get("halt"):
        return "Skips it; it stops again before “%s”" % (
            after.get("title") or "the next stop"
        )
    return "Skips it and carries on"


def _skip_said(stitle: str, after: Optional[dict]) -> str:
    """What a skip did, once it worked: "Skipped Push; the route finished"."""
    if after is None:
        return "Skipped %s; the route finished" % stitle
    nxt = str(after.get("title") or "the next stop")
    if after.get("halt"):
        return "Skipped %s; paused before %s" % (stitle, nxt)
    return "Skipped %s; on to %s" % (stitle, nxt)


def _halted_card(ctx: _Ctx, flight: dict) -> Optional[dict]:
    """A route that stopped on a failed stop."""
    step = _cur_step(flight)
    if not step:
        return None
    fid, sid = str(flight.get("id") or ""), str(step.get("id") or "")
    title = str(flight.get("session") or "")
    row = ctx.by_title.get(title) or {}
    stitle = str(step.get("title") or "the stop")
    ss = (flight.get("step_states") or {}).get(sid) or {}
    detail = ss.get("detail") if isinstance(ss.get("detail"), dict) else {}
    reason = _first(detail.get("failed_reason"), flight.get("reason"), ss.get("note"))
    spath = "/api/flights/%s/steps/%s" % (_enc(fid), _enc(sid))
    yes_w, no_w = _words("failed_stop", ctx.words)
    acts: Dict[str, List[dict]] = {
        "yes": [_post(spath + "/op/fix")],
        "no": [_post("/api/flights/%s/cancel" % _enc(fid))]
        + (
            [_send(title, "I stopped the route at “%s”: %s" % (stitle, NOTE))]
            if title
            else []
        ),
        "run_again": [_post(spath + "/retry")],
        "skip": [_post(spath + "/skip")],
    }
    output = str(ss.get("note") or "")
    # A push or PR that failed for want of a remote or a sign-in (judge 7
    # daily 2): no agent can fix that, so "Please fix it" is not offered.
    # No remote: Skip this stop is the Yes. No sign-in: Run it again, once
    # you have signed in. The card says how.
    gap = (
        _gap.for_ship(row, "%s %s" % (reason, output))
        if _step_outward(step) and _gap.of_failure("%s %s" % (reason, output))
        else None
    )
    folds = []
    if output and output != reason:
        folds.append({"id": "output", "title": "Output", "body": output[:4000]})
    folds.append(_details(row, [("Route", flight.get("plan_name") or "")]))
    if title:
        acts["open"] = [_open(title)]
    # A run nobody pressed (a schedule, a webhook, a watched branch) says
    # which run it was (judge 3, D12: "A stop failed", like any other).
    by = run_by(flight)
    if by:
        from backend.web.core import unattended as _un

        run = "%s run" % _un.BY_WORDS.get(by, "automatic").capitalize()
        if flight.get("plan_name"):
            run += " of “%s”" % flight["plan_name"]
        headline = "%s failed at “%s”" % (run, stitle)
    else:
        headline = "“%s” failed" % stitle
    yes = (
        _yes(yes_w, "The agent fixes it, then “%s” runs again" % stitle)
        if title
        else None
    )
    extras = [
        # R runs it again, unless running it sends work out (SPEC §6.3).
        (
            {"label": "Run it again", "op": "run_again", "outward": True}
            if _step_outward(step)
            else {"label": "Run it again", "op": "run_again", "key": "R"}
        ),
        {"label": "Skip this stop", "op": "skip"},
    ] + ([{"label": "Open session", "op": "open"}] if title else [])
    if gap and gap["kind"] == _gap.NO_REMOTE:
        yes = _yes(
            "Skip this stop",
            "%s: nothing to push to. Moves on; the stop is marked skipped" % gap["why"],
        )
        acts["yes"] = acts["skip"]
        extras = [e for e in extras if e["op"] not in ("skip", "run_again")]
    elif gap:
        yes = _yes(
            "Run it again",
            "Runs “%s” again. Sign in first, or it fails the same way" % stitle,
            outward=True,
        )
        acts["yes"] = acts["run_again"]
        extras = [e for e in extras if e["op"] != "run_again"]
    if gap:
        look = {"text": "%s. %s" % (gap["why"], gap["how"])}
    else:
        look = {"text": reason} if reason else None
    return _card(
        ctx,
        "failed_stop",
        "halt:%s:%s@%s" % (fid, sid, ss.get("since") or flight.get("updated") or ""),
        title,
        _num(ss.get("since")) or _num(flight.get("updated")),
        ("%s: %s" % (headline, reason)) if reason else headline,
        "trouble",
        yes=yes,
        no=_no(
            no_w,
            "Ends the route here; the work and branch stay"
            + ("; the agent gets your why" if title else ""),
            note=bool(title),
        ),
        acts=acts,
        look_at=look,
        folds=folds,
        extras=extras,
        subject=title or str(flight.get("plan_name") or ""),
        run_by=by,
        **({"gap": gap} if gap else {}),
    )


def run_by(flight: dict) -> str:
    """Who started a route nobody pressed ("schedule", "hook", "main_push",
    "main_red", the ticket pipeline's "intake"), else "" (core.unattended
    ``is_unattended``)."""
    from backend.web.core import unattended as _un

    return str(flight.get("by") or "") if _un.is_unattended(flight) else ""


def _helper_card(ctx: _Ctx, w: dict) -> dict:
    """One of MindFlock's own processes holds too much memory."""
    h = w.get("helper") if isinstance(w.get("helper"), dict) else {}
    hid = str(h.get("id") or "")
    actions = list(w.get("actions") or [])
    acts: Dict[str, List[dict]] = {}
    yes = no = None
    if "restart_helper" in actions:
        acts["yes"] = [_post("/api/self/restart/%s" % _enc(hid))]
        yes = _yes(
            "Restart it",
            "Restarts %s; its work starts again" % (h.get("label") or "it"),
        )
    if "leave_helper" in actions:
        acts["no"] = [_post("/api/self/leave/%s" % _enc(hid))]
        no = _no(
            "Leave it alone",
            "No restart; it is not raised again until it grows by half",
        )
    # The 0.24 card's other answers [Q12], as extras: Allow it (a server that
    # settles above its allowance), Keep restarting it. Changing the
    # allowance takes a number: the web card's note form, never the phone.
    extras: List[dict] = []
    if "allow_helper" in actions:
        acts["allow"] = [_post("/api/self/allow/%s" % _enc(hid))]
        extras.append({"label": "Allow it", "op": "allow"})
    if "keep_helper" in actions:
        acts["keep"] = [_post("/api/self/keep/%s" % _enc(hid))]
        extras.append({"label": "Keep restarting it", "op": "keep"})
    return _card(
        ctx,
        "memory",
        "helper:%s" % (w.get("key") or hid),
        "",
        _num(w.get("since")),
        _first(
            w.get("reason"),
            "%s holds too much memory" % (h.get("label") or "A MindFlock helper"),
        ),
        "blocked",
        yes=yes,
        no=no,
        acts=acts,
        extras=extras,
        subject=str(h.get("label") or "MindFlock"),
    )


#: The stops whose result is a check of the work (SPEC §6.1.1 "its tests, a
#: route's stops"): a command (the project's tests), CI checks, Verify.
CHECK_STOP_KINDS = ("command", "checks", "verify")


def route_checks(flight: Optional[dict]) -> List[dict]:
    """The checks a route ran for the work (judge 6 daily 10: a card read
    "the agent says so; not checked" though the route had run the tests):
    each command, CI checks and Verify stop that passed, failed or is
    running, in route order, with its receipt or why it failed. A skipped or
    not-yet-reached stop ran nothing and is left out. Pure."""
    if not isinstance(flight, dict):
        return []
    states = (
        flight.get("step_states") if isinstance(flight.get("step_states"), dict) else {}
    )
    out = []
    for st in flight.get("steps") or []:
        if not isinstance(st, dict) or st.get("kind") not in CHECK_STOP_KINDS:
            continue
        ss = (
            states.get(st.get("id"))
            if isinstance(states.get(st.get("id")), dict)
            else {}
        )
        state = str(ss.get("state") or "")
        if state not in ("done", "failed", "running"):
            continue
        d = ss.get("detail") if isinstance(ss.get("detail"), dict) else {}
        name = (
            str(st.get("title") or "").strip()
            or {
                "command": "Its command",
                "checks": "CI checks",
                "verify": "Verify",
            }[st["kind"]]
        )
        why = d.get("receipt") or ss.get("note") or ""
        if state == "running":
            out.append(
                {
                    "name": name,
                    "detail": "still running",
                    "passed": None,
                    "running": True,
                }
            )
        else:
            out.append(
                {
                    "name": name,
                    "detail": _one_line(why, 160)
                    or ("passed" if state == "done" else "failed"),
                    "passed": state == "done",
                }
            )
    return out


def verify_check(row: dict) -> Optional[dict]:
    """The session's own Verify as a check, once it has an answer (passed
    or failed); None while it runs, waits on a person, or never ran. Pure."""
    v = row.get("verify") if isinstance(row.get("verify"), dict) else {}
    state = v.get("state")
    if state not in ("passed", "failed"):
        return None
    steps = v.get("steps") if isinstance(v.get("steps"), dict) else {}
    failed = [f for f in v.get("failed_steps") or [] if isinstance(f, dict)]
    if state == "failed" and failed:
        detail = str(failed[0].get("text") or "") + (
            ": " + str(failed[0].get("note")) if failed[0].get("note") else ""
        )
    elif steps.get("total"):
        detail = "%d of %d steps checked" % (
            int(steps.get("agent_done") or 0),
            int(steps["total"]),
        )
    else:
        detail = str(v.get("detail") or state)
    return {
        "name": "Its Verify",
        "detail": _one_line(detail, 160),
        "passed": state == "passed",
    }


def _review_checks(c: dict, ctx: Optional["_Ctx"] = None) -> List[dict]:
    """Every check that ran for this work (SPEC §6.1.1): its route's
    command, CI checks and Verify stops (:func:`route_checks`), else the
    session's own Verify (:func:`verify_check`); the agent's own claims
    (pass, fail, or NO_PROOF); and an agent's review that is still running.
    ``passed``: True, False, or None (not run, or still running:
    ``running``)."""
    checks: List[dict] = []
    title = str(c.get("session") or "")
    if ctx is not None and title:
        route = ctx.routes.get(title) or {}
        checks.extend(route_checks(route))
        # A route with a Verify stop says it there; else the session's own.
        has_verify = any(
            isinstance(st, dict) and st.get("kind") == "verify"
            for st in route.get("steps") or []
        )
        v = None if has_verify else verify_check(ctx.by_title.get(title) or {})
        if v:
            checks.append(v)
    for x in c.get("claims") or []:
        if not (isinstance(x, dict) and x.get("text")):
            continue
        ev = x.get("evidence") if isinstance(x.get("evidence"), dict) else {}
        res = str(ev.get("result") or "none")
        checks.append(
            {
                "name": str(x["text"]),
                # Whole: a proof is what a person decides from (walk F12).
                "detail": _one_line(
                    ev.get("how") or ev.get("output") or "", HEADLINE_MAX
                )
                or (NO_PROOF if res == "none" else ""),
                "passed": True if res == "pass" else False if res == "fail" else None,
            }
        )
    chk = c.get("check") if isinstance(c.get("check"), dict) else {}
    if chk.get("state") == "working":
        checks.append(
            {
                "name": "An agent's review",
                "detail": "still running (%s)" % (chk.get("session") or "a checker"),
                "passed": None,
                "running": True,
            }
        )
    return checks


def checks_head(checks: List[dict]) -> str:
    """ "all 2 passed" · "1 of 2 failed" · "1 still running" (SPEC §6.1.1)."""
    ran = [k for k in checks if k.get("passed") is not None]
    bad = [k for k in ran if k["passed"] is False]
    running = [k for k in checks if k.get("running")]
    parts = []
    if bad:
        parts.append("%d of %d failed" % (len(bad), len(ran)))
    elif ran:
        parts.append("passed" if len(ran) == 1 else "all %d passed" % len(ran))
    if running:
        parts.append("%d still running" % len(running))
    return " · ".join(parts)


def landed_words(row: dict) -> str:
    """ "PR #312 merged", or "its pull request is merged" with no number: a
    landed session's words, as its pane and sidebar say them
    (frontend lib/tileState "Landed: PR #312 merged")."""
    m = re.search(r"/pull/(\d+)", str(row.get("pr_url") or ""))
    return ("PR #%s merged" % m.group(1)) if m else "its pull request is merged"


def _review_reach(ctx: _Ctx, c: dict) -> dict:
    """How far a Looks good carries this check card's work and the words its
    Yes says (core.carry): ``{far, source, rule, project, name, label,
    effect, outward, careful, key, half}``. The card and the press
    (:func:`review_now`) both read it here."""
    title = str(c.get("session") or "")
    row = ctx.by_title.get(title) or {}
    live = bool(c.get("live", bool(row)))
    rec = ctx.autopilot.get(title) or {}
    cid = str(c.get("id") or "")
    key = _carry.card_key(cid, c.get("finished_at"))
    verdict = c.get("verdict") if isinstance(c.get("verdict"), dict) else {}
    half = verdict.get("half") if isinstance(verdict.get("half"), dict) else None
    # Already landed (judge 7 newcomer 5): its pull request merged at this
    # very commit (``pr_merged``: no new commit, no change since), so there
    # is nothing left to commit, push or open. A change after the merge
    # clears ``pr_merged`` and the card offers to carry it again.
    landed = bool(live and merged(row))
    if landed:
        half = None
    failed = any(k["passed"] is False for k in _review_checks(c, ctx))
    yes_w, _no_w = _words("review", ctx.words)
    base = str(c.get("base") or rec.get("base") or "")
    branch = str(c.get("branch") or "")
    if half and live and half.get("far") in _carry.OUTWARD | {"commit"}:
        # It stopped half way: only the rest, as far as the person said.
        far = str(half["far"])
        done = [s for s in half.get("done") or [] if s in _carry.STEP_ORDER]
        rest = _carry.rest_of(far, done)
        out = {
            "far": far,
            "source": "half",
            "rule": "what is left of your yes",
            "project": "",
            "name": "",
            "label": "Do the rest: " + _carry.rest_words(rest),
            "effect": _carry.rest_effect(done, rest, base, branch),
            "half": {"done": done, "rest": rest, "reason": half.get("reason") or ""},
        }
        key = "%s@half:%s" % (key, half.get("at") or "")
    else:
        r = _carry.reach(
            ctx.carry,
            title=title,
            key=key,
            session_depth=str(rec.get("depth") or ""),
            live=live,
        )
        if landed:
            r = dict(
                r, far="", wanted=r["far"], source="landed", rule=landed_words(row)
            )
        far = r["far"]
        word = yes_w if far else REVIEW_NOTHING_SHIPS.get(ctx.words, yes_w)
        done = bool(live and committed(row))
        label = _carry.label(far, word, failed)
        if done and far == "commit":
            label = "%s: already committed" % (_carry.ANYWAY if failed else word)
        out = dict(
            r,
            label=label,
            effect=(
                "Marks it reviewed — it already landed"
                if landed
                else _carry.effect(far, base, branch, done=done)
            ),
            half=None,
        )
    out["key"] = key
    out["outward"] = far in OUTWARD
    # Nothing to commit: the press says "Already committed", never "Nothing
    # was done" (review.py ``_looks_good``).
    out["committed"] = bool(live and committed(row))
    # A failed check: no key and not the filled button, unless nothing
    # leaves the card (OD-97).
    out["careful"] = bool(failed) and bool(far)
    return out


def review_now(card: dict) -> dict:
    """:func:`_review_reach` for one check card (``addons/todo/review``'s
    public card, ``live`` set) as the live server sees it at this moment:
    what its Yes says and does now. The press compares it with what the
    person saw (core.carry ``check_seen``)."""
    from backend.web.core import autopilot as _autopilot
    from backend.web.core import events as _events

    rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    by_title = {str(r.get("title") or ""): r for r in rows}
    title = str(card.get("session") or "")
    try:
        # The same read the list makes (:func:`decisions`), so the card and
        # the press see one record.
        rec = _autopilot.snapshot().get(title) or {}
    except Exception:  # noqa: BLE001
        rec = {}
    ctx = _Ctx(
        by_title,
        {},
        {title: rec} if rec else {},
        button_words(),
        time.time(),
        carry=_carry.snapshot([by_title[title]] if title in by_title else []),
    )
    # The route the card read its checks from, so a failed one makes the
    # press careful just as it made the card (:func:`route_checks`).
    ctx.routes = _latest_routes({title})
    return _review_reach(ctx, card)


def _latest_routes(titles) -> Dict[str, dict]:
    """The latest route of each of ``titles``, finished ones too. Never
    raises."""
    routes: Dict[str, dict] = {}
    wanted = {str(t) for t in titles if t}
    if not wanted:
        return routes
    try:
        from backend.web.core import flights as _flights

        for f in _flights.list_where(lambda f: f.get("session") in wanted):
            routes.setdefault(str(f.get("session") or ""), f)
    except Exception:  # noqa: BLE001
        return {}
    return routes


def _passed_work(ctx: _Ctx, c: dict) -> Optional[dict]:
    """The check card ``c`` as a deliverable (core.deliverables ``record``)
    when its work passed (core.card_rules ``review_passed``), else None:
    then it is a card."""
    checks = _review_checks(c, ctx)
    changed = ((ctx.carry or {}).get("files") or {}).get(str(c.get("session") or ""))
    paths = [str(f.get("path") or "") for f in changed or () if isinstance(f, dict)]
    ok, _why = _card_rules.review_passed(c, checks, paths)
    if not ok:
        return None
    title = str(c.get("session") or "")
    what = _one_line(c.get("title") or title, 120)
    pr = c.get("pr") if isinstance(c.get("pr"), dict) else {}
    return {
        "key": _carry.card_key(str(c.get("id") or ""), c.get("finished_at")),
        "lineage_id": _lineage(title, ctx.by_title),
        "session": title,
        "words": (
            "%s: %s" % (what, checks_head(checks)) if what else checks_head(checks)
        ),
        "at": _num(c.get("finished_at")) or _num(c.get("updated_at")),
        "link": str(pr.get("url") or ""),
    }


def _review_card(ctx: _Ctx, c: dict) -> dict:
    """A "Ready to check" card: the whole review (SPEC §6.1.1)."""
    title = str(c.get("session") or "")
    row = ctx.by_title.get(title) or {}
    live = bool(c.get("live", bool(row)))
    claims = [x for x in c.get("claims") or [] if isinstance(x, dict) and x.get("text")]
    steps = [x for x in c.get("steps") or [] if isinstance(x, dict) and x.get("text")]
    checks = _review_checks(c, ctx)
    failed = [k for k in checks if k["passed"] is False]
    ok = sum(1 for k in checks if k["passed"] is True)
    d = c.get("diff") if isinstance(c.get("diff"), dict) else {}
    d = {
        "files": int(d.get("files") or 0),
        "added": int(d.get("added") or 0),
        "removed": int(d.get("removed") or 0),
    }
    _yes_w, no_w = _words("review", ctx.words)
    reach = _review_reach(ctx, c)
    far = reach["far"]
    cid = str(c.get("id") or "")
    vpath = "/api/todo/review/%s/verdict" % _enc(cid)
    acts: Dict[str, List[dict]] = {
        # The press's far and words are added by the route from what the
        # person's button showed (routes/decisions.py), and checked there.
        "yes": [_post(vpath, {"verdict": "looks_good"})],
        "agent_check": [_post("/api/todo/review/%s/check" % _enc(cid))],
    }
    no = None
    half = reach.get("half")
    if half:
        # MindFlock's own question about what is left: no note.
        acts["no"] = [_post(vpath, {"verdict": "dismiss"})]
        no = _no("Leave it here", "What is done stays done; nothing more is sent")
    elif live:
        acts["no"] = [_post(vpath, {"verdict": "send_back", "note": NOTE})]
        no = _no(no_w, "You say why and the agent fixes it", note=True)
    folds: List[Optional[dict]] = []
    if claims:
        folds.append(
            {
                "id": "did",
                "title": "What it did",
                "counts": "%d✓ %d✗" % (ok, len(failed)),
                "body": "\n".join(
                    ("✓ " if k["passed"] else "✗ " if k["passed"] is False else "· ")
                    + k["name"]
                    for k in checks
                ),
            }
        )
    if _diff_words(d):
        folds.append(
            {"id": "files", "title": "Files", "counts": _diff_words(d), "body": ""}
        )
    if steps:
        folds.append(
            {
                "id": "how",
                "title": "How to check",
                "counts": str(len(steps)),
                "body": "\n".join(
                    s["text"] + (" — expect: " + s["expect"] if s.get("expect") else "")
                    for s in steps
                ),
            }
        )
    folds.append(_details(row, [("Branch", c.get("branch") or "")] if not row else []))
    look = None
    if failed:
        bad = failed[0]
        if bad["name"] in {str(x["text"]) for x in claims}:
            look = {"text": "%s — its own check of this failed" % bad["name"]}
        else:
            # A route's stop or its Verify: what failed, in its own words.
            look = {"text": "%s failed: %s" % (bad["name"], bad["detail"])}
    elif steps:
        s = steps[0]
        look = {"text": s["text"] + (" " + s["expect"] if s.get("expect") else "")}
    extras = [{"label": "Have an agent review it", "op": "agent_check"}]
    if title and live:
        acts["open"] = [_open(title)]
        extras.append({"label": "Open diff", "op": "open", "key": "D"})
        extras.append({"label": "Open session", "op": "open"})
    files = []
    for f in ((ctx.carry or {}).get("files") or {}).get(title) or []:
        if isinstance(f, dict) and f.get("path"):
            files.append(
                {
                    "path": str(f["path"]),
                    "added": int(f.get("added") or 0),
                    "removed": int(f.get("removed") or 0),
                    # The per-file facts stay on the Diff tab (§5.4): the
                    # card says an overlap once, in its own line.
                    "also_changed_by": [],
                    "imported_by": 0,
                }
            )
    # A title stored cut (before the review store kept names whole) says
    # the session's name instead: never "<start of the task>…".
    named = str(c.get("title") or "").strip()
    if named.endswith("…"):
        named = str(c.get("session") or "").strip()
    headline = _named(
        c.get("summary"),
        _report(row),
        # No summary or report: the web's question, the better of the two
        # texts it had (judge finding 3; the web now prints this headline).
        named and "Finished: %s — does it look right?" % named,
        "Finished work on %s — does it look right?" % (c.get("branch") or "its branch"),
    )
    # The session's line while this is its card (see ``session_line``).
    said = session_line("review", "Ready to review")
    if half:
        headline = _carry.half_line(half["done"], half["rest"], half["reason"])
        rest = [s for s in half.get("rest") or [] if s in HALF_WORDS]
        if rest:
            said = session_line("failed", HALF_WORDS[rest[0]])
    elif reach.get("source") == "landed":
        # It says so first: the pane and the sidebar already say "Landed".
        headline = "Already landed: %s. %s" % (reach["rule"], headline)
        said = session_line("landed", _state_word("landed"))
    return _card(
        ctx,
        "review",
        "check:%s" % reach["key"],
        title,
        _num(c.get("finished_at")),
        headline,
        "to_check",
        yes=_yes(
            reach["label"],
            reach["effect"],
            outward=reach["outward"],
            careful=reach["careful"],
        ),
        no=no,
        acts=acts,
        look_at=look,
        folds=folds,
        extras=extras,
        review={
            "files": files,
            "diff": d,
            "checks": checks,
            "checks_head": checks_head(checks),
            "far": far,
            "far_rule": reach["rule"],
            "far_source": reach["source"],
            # The chip offers the five ends; none on a card whose session is
            # closed (nothing can ship), one that stopped half way, or one
            # whose work already landed (nothing left to ship).
            "far_options": (
                FAR_OPTIONS
                if reach["source"] not in ("closed", "half", "landed")
                else []
            ),
            "project": reach.get("project") or "",
            "project_name": reach.get("name") or "",
            "half": half,
            "review_id": cid,
            "branch": str(c.get("branch") or row.get("branch") or ""),
            "base": str(c.get("base") or ""),
        },
        line=said,
        # The paragraph's first source and the list row's words
        # (core.decisions_story); internal, like _acts.
        _report=str(c.get("summary") or ""),
        _topic=str(c.get("title") or ""),
    )


def _agent_closed(row: dict) -> bool:
    """Its agent stopped and stays down until a person acts."""
    if str(row.get("activity") or "") != "offline":
        return False
    if row.get("status") == "paused" or row.get("pending") or row.get("device"):
        return False
    if row.get("workspace_missing") or row.get("sleeping") or row.get("hidden_by"):
        return False
    if row.get("quiet") or row.get("started") is False:
        return False
    rev = row.get("auto_revive") if isinstance(row.get("auto_revive"), dict) else {}
    return rev.get("state") != "pending"


def _closed_card(ctx: _Ctx, row: dict) -> dict:
    title = str(row.get("title") or "")
    since = _num(row.get("held_since")) or _num(row.get("activity_since"))
    acts = {
        "yes": [_send(title, "")],
        "no": [_local("dismiss")],
        "open": [_open(title)],
    }
    failure = (
        row.get("turn_failure") if isinstance(row.get("turn_failure"), dict) else {}
    )
    # A worker names its lead (SPEC §6.4: "an agent that closed, a worker
    # too"): the lead waits on it, and Open <lead> is one click away.
    lead = str(row.get("parent") or "")
    extras = [{"label": "Open session", "op": "open"}]
    look_at = None
    if lead:
        acts["open_lead"] = [_open(lead)]
        extras.insert(0, {"label": "Open %s" % lead, "op": "open_lead"})
        look_at = {"text": "A worker of %s, which is still waiting for it" % lead}
    return _card(
        ctx,
        "agent_closed",
        "closed:%s@%s" % (title, since),
        title,
        since,
        _first(
            failure.get("message") and "Its agent stopped: %s" % failure.get("message"),
            row.get("held_reason")
            and "Its agent stayed closed: %s" % row.get("held_reason"),
            "Its agent closed. Nothing runs until it starts again",
        ),
        "trouble",
        yes=_yes(
            "Restart it", "Starts the agent again in the same session, with its history"
        ),
        no=_no("Leave it closed", "Stays closed; the work and the branch stay"),
        acts=acts,
        look_at=look_at,
        folds=[_details(row)],
        extras=extras,
    )


#: How long after its autopilot opened a session's PR the row may still read
#: "pushed" with no PR: the tick that reads the PR comes after.
PR_CATCH_UP_S = 300.0


def _pr_on_the_way(rec: dict, row: Optional[dict] = None, now: float = 0.0) -> bool:
    """Is a running autopilot record carrying its session to a PR (or past
    it, to a merge)? Halted: no, nothing will open it by itself. Done: only
    in the moment after it opened the PR (its step "pr", ``row``'s branch,
    :data:`PR_CATCH_UP_S`), while the row, read by the tick before, still
    says "pushed" and knows no PR: "Ready for PR · Open the PR" then was a
    card for a PR already open, and the next card after a Yes went to it
    (the r8 walk: after docs-refresh, release-notes came back)."""
    if rec.get("depth") not in ("pr", "merge"):
        return False
    if rec.get("state") == "running":
        return True
    if rec.get("state") != "done" or rec.get("step") != "pr" or row is None:
        return False
    branch = str(rec.get("branch") or "")
    if branch and branch != str(row.get("branch") or ""):
        return False
    at = _num(rec.get("updated"))
    return bool(at) and (now or time.time()) - at <= PR_CATCH_UP_S


def pr_failed(rec: dict) -> str:
    """Why a Yes that went to a PR stopped after its push ("" = it didn't):
    its Fast-track run halted on the way to the PR, with a reason. The card
    and the bell say it (judge 3, D10: the reason lived only in a 6-second
    toast and on Routes › Running by itself)."""
    if rec.get("state") != "halted" or rec.get("depth") not in ("pr", "merge"):
        return ""
    return _one_line(rec.get("reason") or "", 200)


#: What a session's line says for the part of a ship that didn't happen
#: (a review card that stopped half way): the first step left.
HALF_WORDS = {
    "commit": "Not committed",
    "push": "Push didn't go",
    "pr": "PR didn't open",
    "merge": "Not merged",
}
#: A ready_for_pr card whose PR step failed: the session's line.
PR_FAILED_WORD = "PR didn't open"


def session_line(state: str, word: str) -> dict:
    """``{state, word}``: what the session's line says while this card is its
    one card (judge 8 daily 5). The sidebar, the phone's list and Needs you's
    own list row read it from the card, so a line is never calmer than its
    card: no second rule decides it. ``state`` is a state id of the words
    table (``failed``, ``review``, ``landed``)."""
    return {"state": state, "word": word}


#: The PR route's own lead-in to the tool's words (server ``/pr``): after
#: "couldn't open the PR" it only says the same thing twice.
_PR_LEAD_IN = "failed to open a pull request"


def pr_failed_line(reason: str) -> str:
    """ "Pushed, but couldn't open the PR: <reason>" (the card's headline,
    and Work open's ``why``: one rule). The PR route's "failed to open a
    pull request: " lead-in is left out: the line already says so."""
    why = " ".join(str(reason or "").split())
    if why.lower().startswith(_PR_LEAD_IN):
        why = why[len(_PR_LEAD_IN) :].lstrip(" :")
    why = why.rstrip(".")
    return "Pushed, but couldn't open the PR" + (": " + why if why else "")


#: The list row's words for finished work nobody committed (walk F7).
FINISHED_WORD = "Finished, not committed"
#: The same for a turn that ended at your No (F5): it stopped, it did not
#: finish.
STOPPED_AT_NO_WORD = "Stopped at your No"
#: How soon after your No the turn must have ended to have ended at it.
STOPPED_AT_NO_S = 60.0


def _stopped_at_no(ctx: _Ctx, row: dict) -> bool:
    """Whether ``row``'s last turn ended at your No to its permission: your
    newest answer to it is a No (a card's op, or the answer block's button
    words), with no words for the agent, not taken back, and the turn ended
    within :data:`STOPPED_AT_NO_S` of it. The agent then stopped and waits;
    it did not do what it was asked."""
    title = str(row.get("title") or "")
    mine = [a for a in ctx.answers() if a.get("session") == title]
    if not title or not mine:
        return False
    last = max(mine, key=lambda a: _num(a.get("at")))
    said = str(last.get("said") or "").strip().lower()
    refused = last.get("op") == "no" or (
        not last.get("op") and (said == "no" or said.startswith("no,"))
    )
    if not refused or last.get("kind") != "permission":
        return False
    if last.get("undone") or str(last.get("note") or "").strip():
        return False
    ended = _num(row.get("activity_since")) - _num(last.get("at"))
    return 0 <= ended <= STOPPED_AT_NO_S


def _folder_of(row: dict) -> str:
    path = str(row.get("path") or "")
    return os.path.realpath(path) if path else ""


def _shares_folder(ctx: _Ctx, row: dict) -> str:
    """Another session on this computer working in the SAME folder as an
    in-place ``row``, or "". The server never commits one session's work
    there (``lanes.shared_checkout``): a commit would hold both sessions'."""
    if not row.get("in_place"):
        return ""
    mine = _folder_of(row)
    if not mine:
        return ""
    title = row.get("title")
    for other, o in ctx.by_title.items():
        if other != title and not o.get("device") and _folder_of(o) == mine:
            return str(other)
    return ""


def _finished_card(ctx: _Ctx, row: dict, reviewed: set) -> Optional[dict]:
    """Its agent finished a turn and left work nobody committed (walk F7: a
    plain session's work never had a card, and Not done yet said only "Not
    merged yet"). The card says what is there and offers the next step: a
    commit, on this computer, that pushes nothing. Not while it works or
    asks, not with a Ready to check card of its own (``reviewed``), not
    while Fast-track carries it or its lane says to leave it."""
    title = str(row.get("title") or "")
    if not title or title in reviewed or row.get("device") or row.get("hidden_by"):
        return None
    if str(row.get("activity") or "") != "idle" or not row.get("last_turn"):
        return None
    if row.get("asking") or row.get("sleeping") or row.get("workspace_missing"):
        return None
    if str(row.get("stage") or "") not in ("agent", "") or merged(row):
        return None
    d = row.get("diff_stat") if isinstance(row.get("diff_stat"), dict) else {}
    left = d.get("uncommitted") if isinstance(d.get("uncommitted"), dict) else {}
    n = int(_num(left.get("files")))
    if n <= 0:
        return None
    rec = ctx.autopilot.get(title) or {}
    lane = row.get("lane") if isinstance(row.get("lane"), dict) else {}
    if rec.get("state") == "running" or lane.get("target") == "leave":
        return None
    files = "%d file%s" % (n, "" if n == 1 else "s")
    branch = str(row.get("branch") or "")
    topic = str(row.get("purpose") or row.get("task") or "").strip()
    headline = "Finished with %s changed, not committed yet" % files
    if topic:
        headline = "%s: %s changed, not committed yet" % (_one_line(topic, 120), files)
    more: Dict[str, object] = {}
    if _stopped_at_no(ctx, row):
        # Not "<the task>: …": it stopped at your No, it didn't do the task.
        headline = "%s: %s changed, not committed yet" % (STOPPED_AT_NO_WORD, files)
        more["line"] = session_line("idle", STOPPED_AT_NO_WORD)
    acts = {
        "yes": [_post("/api/instances/%s/ship-now" % _enc(title), {"lane": "commit"})],
        "no": [_send(title, "Not yet: " + NOTE)],
        "open": [_open(title)],
    }
    yes = _yes(
        "Commit it",
        "Commits its %s%s; nothing is pushed"
        % (files, " on " + branch if branch else ""),
    )
    look = None
    sharer = _shares_folder(ctx, row)
    if sharer:
        # No button it can't keep: the server refuses this commit.
        yes = None
        acts.pop("yes")
        look = {
            "text": "MindFlock can't commit it by itself: %s works in this same "
            "folder, and a commit here would hold both sessions' work." % sharer
        }
    diff = {
        "files": n,
        "added": int(_num(left.get("additions"))),
        "removed": int(_num(left.get("deletions"))),
    }
    return _card(
        ctx,
        "finished",
        "finished:%s@%s" % (title, _num(row.get("activity_since"))),
        title,
        _num(row.get("activity_since")),
        headline,
        "to_check",
        yes=yes,
        no=_no("Not yet…", "The agent gets your why", note=True),
        look_at=look,
        acts=acts,
        folds=[
            (
                {
                    "id": "files",
                    "title": "Files",
                    "counts": _diff_words(diff),
                    "body": "",
                }
                if _diff_words(diff)
                else None
            ),
            _details(row),
        ],
        extras=[{"label": "Open session", "op": "open"}],
        _topic=topic,
        **more,
    )


def _ready_for_pr(ctx: _Ctx, row: dict) -> Optional[dict]:
    """Pushed, ready for a PR (and nobody said to stop at push). A Yes whose
    PR step failed says so, with the reason, and Try again."""
    if row.get("stage") != "pushed" or row.get("pr_merged") or row.get("pr_url"):
        return None
    if str(row.get("activity") or "") != "idle" or row.get("device"):
        return None
    lane = row.get("lane") if isinstance(row.get("lane"), dict) else {}
    if lane.get("target") == "push":
        return None
    title = str(row.get("title") or "")
    rec = ctx.autopilot.get(title) or {}
    if _pr_on_the_way(rec, row, ctx.now):
        # The autopilot is opening this PR (a Yes that ships, Fast-track):
        # asking for it again would be a second press for one job and one
        # more on the count. It comes back if the run stops (the PR failed,
        # or nothing can open one: the halt says why).
        return None
    base = str(rec.get("base") or "")
    failed = pr_failed(rec)
    acts = {
        "yes": [_post("/api/instances/%s/make-pr" % _enc(title))],
        "no": [_send(title, "Not yet: " + NOTE)],
        "open": [_open(title)],
    }
    d = _diff(row)
    return _card(
        ctx,
        "ready_for_pr",
        "pr:%s@%s" % (title, row.get("branch") or ""),
        title,
        _num(row.get("activity_since")),
        (
            pr_failed_line(failed)
            if failed
            else _first(
                _report(row),
                row.get("purpose") and "Pushed: %s" % row.get("purpose"),
                "Its work is pushed and ready for a PR",
            )
        ),
        "to_check",
        yes=(
            _yes(
                "Try again",
                "Opens the PR into %s again" % (base or "its base branch"),
                outward=True,
            )
            if failed
            else _yes(
                "Open the PR",
                "Into %s, title from the commits" % (base or "its base branch"),
                outward=True,
            )
        ),
        no=_no("Not yet…", "The agent gets your why", note=True),
        acts=acts,
        folds=[
            (
                {"id": "files", "title": "Files", "counts": _diff_words(d), "body": ""}
                if _diff_words(d)
                else None
            ),
            _details(row),
        ],
        extras=[
            {"label": "Pick the base…", "op": "open"},
            {"label": "Open session", "op": "open"},
        ],
        line=(
            session_line("failed", PR_FAILED_WORD)
            if failed
            else session_line("review", "Ready for a PR")
        ),
    )


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #
def _with_answer(fn: Callable[[_Ctx, dict], dict]) -> Callable[[_Ctx, dict], dict]:
    """``fn``'s card with ``answer``: the one answer block's model
    (core.answer_block), what every reader draws the prompt from."""

    def build_one(ctx: _Ctx, w: dict) -> dict:
        card = fn(ctx, w)
        if not isinstance(card, dict):
            return card
        title = str(w.get("title") or "")
        row = ctx.by_title.get(title) or {}
        asking = row.get("asking") if isinstance(row.get("asking"), dict) else {}
        dialog = (
            asking.get("dialog") if isinstance(asking.get("dialog"), dict) else None
        )
        text = str(w.get("text") or asking.get("text") or card.get("headline") or "")
        if w.get("kind") == "question" or (
            dialog is None and asking.get("kind") != "dialog"
        ):
            # A question in its reply: answered by typing.
            dialog = {
                "kind": "question",
                "question": text,
                "parsed": False,
                "options": [],
            }
        elif dialog is None:
            # A prompt whose answers MindFlock could not read: unread (its
            # terminal, or the session), never a box to type into a menu.
            dialog = {"question": text, "parsed": False, "options": []}
        path = str(row.get("path") or "")
        card["answer"] = _ab.model(dialog, folder=path, where=row.get("repo") or "")
        return card

    return build_one


_WAITING_BUILDERS: Dict[str, Callable[[_Ctx, dict], Optional[dict]]] = {
    "prompt": _with_answer(_prompt_card),
    "question": _with_answer(_question_card),
    "approve": _ship_card,
    "flight_you": _stop_card,
    "helper_memory": _helper_card,
}


def build(
    rows: Iterable[dict],
    waiting: Iterable[dict],
    *,
    now: float,
    words: str = DEFAULT_WORDS,
    flights: Iterable[dict] = (),
    reviews: Iterable[dict] = (),
    followups: Iterable[dict] = (),
    autopilot: Optional[Dict[str, dict]] = None,
    dismissed: Iterable[str] = (),
    session: str = "",
    cards_in: Iterable[dict] = (),
    plans: Iterable[dict] = (),
    gaps: Optional[List[str]] = None,
    carry: Optional[dict] = None,
    routes: Optional[Dict[str, dict]] = None,
    trust: Iterable[dict] = (),
    narrow: Optional[Callable[[List[dict]], List[dict]]] = None,
    finish_lines: Iterable[dict] = (),
    annotate: Optional[Callable[[List[dict]], None]] = None,
    order: Optional[Callable[[dict], tuple]] = None,
    answers: "Iterable[dict] | Callable[[], Iterable[dict]]" = (),
    delivered: Optional[List[dict]] = None,
    rules: bool = False,
) -> List[dict]:
    """The cards, in the list's order: by band (:data:`BANDS`), oldest first
    inside each. One card per session at a time — its most urgent, then its
    oldest; the next takes its place once that one is answered.

    ``rows``: the instance rows (``GET /api/instances``). ``waiting``: the
    outbox's ``waiting`` group (the one list). ``flights``: the unfinished
    flights (a halted or paused one is a card here; one parked on you is
    already a ``flight_you`` waiting row). ``reviews``: the open Ready to
    check cards. ``followups``: the follow-ups in ``needs_you``.
    ``autopilot``: the Fast-track records (how far a Yes carries the work).
    ``dismissed``: card ids the person left ("Leave it closed").
    ``rules``: what becomes a card (core.card_rules) — housekeeping kinds
    left out, and a check card whose work passed left out and appended to
    ``delivered`` as a deliverable; the live list (:func:`decisions`) sets
    it, a builder's own tests read every card it can make.
    ``cards_in``: cards built elsewhere in this contract (core.placement's
    "Can <device> take sessions…?", core.memory_episode's Ask-me move,
    providers.profile_home's "Share conversation history…?",
    core.limit_switch's "Continue … on Work?").
    ``plans``: the Verify checklists (a standalone Verify is a card,
    :func:`decisions_extra.standalone_verify_cards`). The follow-ups, to-dos,
    Verify, plans, scheduled failures and failing checks are built in
    :mod:`backend.web.core.decisions_extra`. ``gaps``: when a list, the name
    of every part whose cards could not be built is added to it (the list
    then lacks cards it would show).
    ``carry``: core.carry's snapshot (how far each check card's Yes goes,
    its changed files); None reads as an updating home with nothing set.
    ``routes``: each check card's session's latest route, finished ones
    too: the checks it ran go on the card (:func:`route_checks`).
    ``trust``: the open requests of core.setup_trust (``public`` form): one
    card each (:func:`decision_kinds.trust_card`), plus any a row's setup or
    check status carries that the list lacks. A route stop parked on one is
    that card, never a second "stop" card beside it.
    ``narrow``: drops the cards another card speaks for
    (``work_open_cards.one_card_per_work``), BEFORE one card per session is
    kept: else a card it drops could take its session's place and leave the
    session with none (judge 10, daily 1: a failed live check's own Verify
    card won the place, then went, and Needs you was empty).
    ``finish_lines``: core.projects ``finish_line_asks`` (one "Is this the
    finish line?" card each). ``annotate`` (core.projects
    ``annotate_cards``) puts ``project`` and ``if_no_answer`` on the cards,
    and ``order`` (``card_order``) is the order inside a band before age:
    the last open point, a named person waits, more points behind.
    Without them every card still says ``if_no_answer``."""
    from backend.web.core import decisions_extra as _extra

    rows = [r for r in rows if isinstance(r, dict)]
    by_title: Dict[str, dict] = {}
    for r in rows:
        by_title.setdefault(str(r.get("title") or ""), r)
    fl_by_id = {
        str(f.get("id")): f
        for f in flights or ()
        if isinstance(f, dict) and f.get("id")
    }
    ctx = _Ctx(by_title, fl_by_id, dict(autopilot or {}), words, now, carry=carry)
    ctx.answers_src = answers
    # Sessions with an open Ready to check card: that card speaks for their
    # finished work (no "finished, not committed" beside it).
    reviewed = {
        str(c.get("session") or "")
        for c in reviews or ()
        if isinstance(c, dict) and _review_open(c)
    }
    ctx.routes = dict(routes or {})
    cards: List[dict] = []

    def add(card: Optional[dict]) -> None:
        if card is not None:
            cards.append(card)

    def gap(what: str) -> None:
        if gaps is not None and what not in gaps:
            gaps.append(what)

    # MindFlock holds something back and asks (core.setup_trust): one card
    # per open request. A route stop parked on a request is that card.
    from backend.web.core import decision_kinds as _kinds

    asked: set = set()
    reqs = [r for r in trust or () if isinstance(r, dict)]
    known = {str(r.get("id") or "") for r in reqs}
    reqs += [r for r in _kinds.row_requests(rows) if str(r.get("id")) not in known]
    for req in reqs:
        try:
            card = _kinds.trust_card(ctx, req)
        except Exception:  # noqa: BLE001
            gap("trust")
            continue
        if card is not None and card["id"] not in asked:
            asked.add(card["id"])
            add(card)
    have = {str((c.get("trust") or {}).get("id") or "") for c in cards}
    for w in waiting or ():
        if not isinstance(w, dict):
            continue
        kind = str(w.get("kind") or "")
        if kind == "flight_you":
            fl = ctx.flights.get(str((w.get("flight") or {}).get("id") or ""))
            parked = _kinds.parked_on(
                fl, str((w.get("flight") or {}).get("step") or "")
            )
            if parked is not None:
                # Parked on a person's approval of its command: the request's
                # card speaks for it; with no request to approve (its folder
                # couldn't be read) a card that says so, with no Approve.
                if not parked or parked not in have:
                    try:
                        add(
                            _kinds.unreadable_stop_card(
                                ctx, fl, str(w.get("reason") or "")
                            )
                        )
                    except Exception:  # noqa: BLE001
                        gap("waiting")
                continue
        fn = _extra.WAITING_BUILDERS.get(kind) or _WAITING_BUILDERS.get(kind)
        try:
            add(fn(ctx, w) if fn else _team_card(ctx, w))
        except Exception:  # noqa: BLE001 — one odd row never empties the list
            gap("waiting")
            continue
    for f in fl_by_id.values():
        try:
            if f.get("state") == "halted":
                add(_halted_card(ctx, f))
            elif f.get("state") == "paused" and _halt_point(f):
                add(_paused_card(ctx, f))
        except Exception:  # noqa: BLE001
            gap("flights")
            continue
    for c in reviews or ():
        if isinstance(c, dict) and _review_open(c) and not _past_review(ctx, c):
            try:
                # Finished work that passed is not a card: it is a
                # deliverable of its project (core.card_rules, w200).
                done = _passed_work(ctx, c) if rules else None
                if done is not None:
                    if delivered is not None:
                        delivered.append(done)
                    continue
                add(_review_card(ctx, c))
            except Exception:  # noqa: BLE001
                gap("reviews")
                continue
    for f in followups or ():
        if isinstance(f, dict) and f.get("status") == "needs_you":
            try:
                add(_extra.followup_card(ctx, f))
            except Exception:  # noqa: BLE001
                gap("followups")
                continue
    for c in cards_in or ():
        if isinstance(c, dict) and c.get("id") and c.get("band") in BANDS:
            ask = MINDFLOCK_ASKS.get(str(c.get("kind") or ""))
            add(dict(c, band="blocked", glyph=ask) if ask else c)
    # A session that waits for its agent's sign-in, or couldn't start for
    # good (core.decisions_start): one card speaks for it, and its other
    # cards (a first-run screen read as a question, "Agent closed") wait.
    blocked: set = set()
    try:
        from backend.web.core import decisions_start as _start

        start_cards, blocked = _start.cards(ctx, rows)
        for card in start_cards:
            add(card)
    except Exception:  # noqa: BLE001
        gap("sessions")
    if blocked:
        cards[:] = [
            c
            for c in cards
            if c["kind"] in ("sign_in", "couldnt_start")
            or ((c.get("session") or {}).get("title") or "") not in blocked
        ]
    for r in rows:
        if r.get("device") or r.get("pending"):
            continue
        if str(r.get("title") or "") in blocked:
            continue
        try:
            for card in _extra.row_cards(ctx, r):
                add(card)
            if _agent_closed(r):
                add(_closed_card(ctx, r))
            add(_ready_for_pr(ctx, r))
            add(_finished_card(ctx, r, reviewed))
        except Exception:  # noqa: BLE001
            gap("sessions")
            continue

    try:
        for card in _extra.standalone_verify_cards(ctx, plans or (), rows):
            add(card)
    except Exception:  # noqa: BLE001
        gap("plans")
    for ask in finish_lines or ():
        try:
            add(_finish_line_card(ctx, ask))
        except Exception:  # noqa: BLE001
            gap("projects")

    if narrow is not None:
        try:
            cards = list(narrow(cards))
        except Exception:  # noqa: BLE001 — never empties the list
            gap("narrow")
    _steps_seen(rows)
    if annotate is not None:
        try:
            annotate(cards)
        except Exception:  # noqa: BLE001 — the cards go out without it
            gap("projects")
    for c in cards:
        c.setdefault("if_no_answer", {"text": IF_NO_ANSWER})
    gone = set(dismissed or ())
    seen_ids = set()
    bands = {b: i for i, b in enumerate(BANDS)}

    def in_band(c: dict) -> tuple:
        try:
            return order(c) if order is not None else ()
        except Exception:  # noqa: BLE001
            return ()

    cards.sort(key=lambda c: (bands.get(c["band"], 9), in_band(c), c["since"] or now))
    out: List[dict] = []
    held = set()
    for c in cards:
        if c["id"] in gone or c["id"] in seen_ids:
            continue
        if rules and c.get("kind") in _card_rules.HOUSEKEEPING:
            # About MindFlock itself: never a card (core.card_rules).
            continue
        title = (c.get("session") or {}).get("title") or ""
        if title:
            if title in held:
                continue
            held.add(title)
        seen_ids.add(c["id"])
        out.append(c)
    _same_asks(out)
    if session:
        out = [
            c for c in out if ((c.get("session") or {}).get("title") or "") == session
        ]
    return out


def _finish_line_card(ctx: _Ctx, ask: dict) -> Optional[dict]:
    """ "Is this the finish line?" for a project whose proposed points wait
    for a person (core.projects ``finish_line_asks``). Sounds good agrees
    (person only: the projects route refuses an agent); Let's change it…
    takes the card off the list and the page opens the finish line, where
    nothing is agreed until the person says so."""
    pid = str(ask.get("project_id") or "")
    points = [s for s in ask.get("statements") or [] if isinstance(s, dict)]
    if not pid or not points:
        return None
    yes_w, no_w = _words("finish_line", ctx.words)
    acts: Dict[str, List[dict]] = {
        "yes": [_post("/api/project/%s/statements" % _enc(pid), {"agree": True})],
        "no": [_local("dismiss")],
    }
    n = len(points)
    return _card(
        ctx,
        "finish_line",
        "finish:%s" % pid,
        "",
        float(ask.get("since") or 0.0),
        "Is this the finish line?",
        "to_check",
        yes=_yes(
            yes_w,
            "The project is done when %s"
            % ("this point is true" if n == 1 else "these %d points are true" % n),
        ),
        no=_no(
            no_w,
            "Nothing is agreed; change the points on the project's page",
        ),
        acts=acts,
        subject=str(ask.get("name") or ""),
        # The points themselves, where every client draws a card's words:
        # nobody agrees to a finish line they cannot read.
        look_at={
            "text": " · ".join(
                "%d. %s" % (int(s.get("n") or i + 1), str(s.get("text") or ""))
                for i, s in enumerate(points)
            )
        },
        finish_line={
            "project_id": pid,
            "name": str(ask.get("name") or ""),
            "hash": str(ask.get("hash") or ""),
            "statements": [
                {
                    "id": str(s.get("id") or ""),
                    "n": int(s.get("n") or i + 1),
                    "text": str(s.get("text") or ""),
                    "proof_kinds": list(s.get("proof_kinds") or []),
                }
                for i, s in enumerate(points)
            ],
        },
        project=dict(ask.get("line") or {}) or None,
    )


def _same_asks(cards: List[dict]) -> None:
    """Name, on each permission card, the other cards asking the very same
    command (``answer.also``: ``[{title, id}]``), so one press can answer
    them all, each through its own card's op (w138). In place."""
    groups: Dict[str, List[dict]] = {}
    for c in cards:
        a = c.get("answer")
        if c.get("kind") != "permission" or not isinstance(a, dict):
            continue
        cmd = str((a.get("what") or {}).get("command") or "")
        if a.get("shape") == "permission" and cmd and (c.get("yes") or {}).get("op"):
            groups.setdefault(cmd, []).append(c)
    for same in groups.values():
        if len(same) < 2:
            continue
        for c in same:
            c["answer"] = dict(
                c["answer"],
                also=[
                    {
                        "title": (o.get("session") or {}).get("title") or "",
                        "id": o["id"],
                    }
                    for o in same
                    if o is not c
                ],
            )


def _halt_point(flight: dict) -> bool:
    try:
        from backend.web.core import flights as _flights

        return flight.get("reason") == _flights.HALT_POINT
    except Exception:  # noqa: BLE001
        return flight.get("reason") == "halt point"


def _review_open(card: dict) -> bool:
    verdict = card.get("verdict") if isinstance(card.get("verdict"), dict) else {}
    return (verdict.get("state") or "open") == "open" and not card.get("closed")


def public(card: dict) -> dict:
    """The card as the API serves it (the internal plan left out), with the
    list row's words and what it is about (core.needs_you ``decorate``)."""
    from backend.web.core import needs_you as _needs_you

    return {k: v for k, v in _needs_you.decorate(card).items() if not k.startswith("_")}


def summary(cards: List[dict]) -> dict:
    """``{count, counts: {band: n}, groups, head, parts}`` — the one count
    and its parts (core.needs_you ``overview``), the same for every reader."""
    from backend.web.core import needs_you as _needs_you

    return _needs_you.overview(cards)


def find(cards: List[dict], card_id: str) -> Optional[dict]:
    return next((c for c in cards if c["id"] == card_id), None)


def acts(card: dict, op: str) -> Optional[List[dict]]:
    """The calls ``op`` makes on ``card`` (None: not an op of this card)."""
    named = {(card.get("yes") or {}).get("op"), (card.get("no") or {}).get("op")}
    named |= {x.get("op") for x in card.get("extras") or []}
    named |= {x.get("op") for x in ((card.get("choice") or {}).get("options") or [])}
    if op not in named:
        return None
    return list((card.get("_acts") or {}).get(op) or [])


#: The body fields a step may carry the note in. Every builder puts
#: :data:`NOTE` at the end of one of them; anything else in a step (a path,
#: an id) is never filled, whatever it holds.
NOTE_FIELDS = ("text", "note")


def fill_note(call: dict, note: str) -> dict:
    """``call`` with the note put where it goes: the :data:`NOTE` that ends a
    :data:`NOTE_FIELDS` field of its body. A ``{note}`` an agent wrote into a
    path or into the words before it stays as written."""
    body = dict(call.get("json") or {})
    for k in NOTE_FIELDS:
        v = body.get(k)
        if isinstance(v, str) and v.endswith(NOTE):
            body[k] = (v[: -len(NOTE)] + note).strip()
    return dict(call, json=body)


# --------------------------------------------------------------------------- #
# Left on purpose ("Leave it closed")
# --------------------------------------------------------------------------- #
_LOCK = threading.Lock()
_DISMISSED: Dict[str, float] = {}
_LOADED = [False]
#: A dismissal is forgotten after this long (the ask it named is long gone).
DISMISS_KEEP_S = 14 * 86400.0


def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / "decisions.json"
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / "decisions.json"
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def _load_locked() -> None:
    if _LOADED[0]:
        return
    _LOADED[0] = True
    path = _store_path()
    if path is None:
        return
    try:
        data = json.loads(path.read_text("utf-8"))
        for k, v in (data.get("dismissed") or {}).items():
            _DISMISSED[str(k)] = float(v)
    except Exception:  # noqa: BLE001 — missing or unreadable: none dismissed
        pass


def _save_locked() -> None:
    path = _store_path()
    if path is None:
        return
    try:
        from backend.fsutil import atomic_write_text

        atomic_write_text(path, json.dumps({"dismissed": _DISMISSED}, indent=1))
    except Exception:  # noqa: BLE001 — memory still holds it
        pass


def dismiss(card_id: str, now: Optional[float] = None) -> None:
    now = time.time() if now is None else now
    with _LOCK:
        _load_locked()
        for k in [k for k, ts in _DISMISSED.items() if now - ts > DISMISS_KEEP_S]:
            _DISMISSED.pop(k, None)
        _DISMISSED[card_id] = now
        _save_locked()
    poke()


def dismissed() -> List[str]:
    with _LOCK:
        _load_locked()
        return list(_DISMISSED)


# --------------------------------------------------------------------------- #
# The live list
# --------------------------------------------------------------------------- #
def rows_published() -> bool:
    """Whether the session rows the list is built from are known: the
    server's instances tick has published them (``server._SNAPSHOT_AT``).
    Before the first tick after a start the snapshot is empty, and a list
    built from it lacks every card a session row makes. True when no server
    runs in this process (nothing would ever publish them)."""
    import sys

    srv = sys.modules.get("backend.web.server")
    return srv is None or bool(getattr(srv, "_SNAPSHOT_AT", 1.0))


#: The card kinds each source named in ``gaps`` makes (None: it feeds every
#: kind). A reader that acts on a card's absence while a source can't be read
#: holds back only for the kinds that source makes (addons/notify_app's rule
#: 5); a name not here counts as every kind. A source that makes no card
#: (``autopilot``) holds back nothing once its first minutes have passed.
GAP_KINDS: Dict[str, Optional[frozenset]] = {
    "sessions": None,  # the rows: every kind hangs on them
    "waiting": frozenset(
        {
            "choice",
            "permission",
            "question",
            "ship",
            "team_step",
            "plan",
            "ready_for_pr",
            "stop",
            "verify_stop",
            "memory",
            "scheduled_failure",
            "approval",
        }
    ),
    "flights": frozenset({"stop", "verify_stop", "paused", "failed_stop"}),
    "helpers": frozenset({"memory"}),
    "todos": frozenset({"approval"}),
    "unattended": frozenset({"scheduled_failure"}),
    "reviews": frozenset({"review"}),
    "followups": frozenset({"followup"}),
    "autopilot": frozenset(),
    "placement": frozenset({"device_takes"}),
    "memory": frozenset({"memory_move"}),
    "history": frozenset({"share_history"}),
    "limit_switch": frozenset({"account_switch"}),
    "plans": frozenset({"verify"}),
    "overlap": frozenset({"overlap", "review"}),
    # core.projects: its finish-line cards (the other cards only miss their
    # project line and keep the plain "If you don't answer").
    "projects": frozenset({"finish_line"}),
    # core.decisions_home: Home's own questions.
    "home": frozenset({"home_held", "home_interview", "home_confirm"}),
}


def gap_kinds(name: str) -> Optional[frozenset]:
    """The card kinds the source ``name`` (a ``gaps`` entry) makes; None:
    every kind."""
    return GAP_KINDS.get(str(name), None)


def _schedule_failures_in_bell() -> bool:
    """Whether a scheduled run that failed or did not start is told only in
    the bell (``flights.schedule_failures``), not as a Needs you card."""
    try:
        from backend.config import settings as _settings

        return _settings.load_settings().flights.schedule_failures == "bell"
    except Exception:  # noqa: BLE001 — the list never fails on a setting
        return False


#: A question-tool prompt as read off its screen, per session: title →
#: (the ask's signature, when it was read, the ``/dialog`` body or None).
_PROMPT_MEMO: Dict[str, Tuple[str, float, Optional[dict]]] = {}
_PROMPT_LOCK = threading.Lock()
#: A read is kept this long for the same ask (a failed read for less), so
#: the list, rebuilt on every event, captures a pane at most this often.
PROMPT_READ_S = 20.0
PROMPT_RETRY_S = 4.0


def _screen_prompt(title: str, row: dict) -> Optional[dict]:
    """``GET /dialog``'s own reader for ``title``: the prompt on its screen,
    read with the colours a question-tool prompt's keys need."""
    from backend.session import tmux as _tmux
    from backend.web.core import agent_io as _agent_io

    body, err = _agent_io.current_dialog(
        _tmux.to_mindflock_tmux_name(title), str(row.get("program") or "")
    )
    return body if err is None and isinstance(body, dict) else None


def _answered_off(rows: List[dict]) -> List[dict]:
    """``agent_io.answered_off``: an ask the answer path marked answered is
    no card from the answer on (never fails the list)."""
    try:
        from backend.web.core import agent_io as _agent_io

        return _agent_io.answered_off(rows)
    except Exception:  # noqa: BLE001
        return rows


def read_prompts(
    rows: List[dict],
    read: Optional[Callable[[str, dict], Optional[dict]]] = None,
    now: Optional[float] = None,
) -> List[dict]:
    """``rows`` with each question-tool prompt's answers in its
    ``asking.dialog``. The row leaves them out (core.asking ``_first_paint``:
    the probe's capture has no colours, and the keys are read from them), so
    a card built from the row alone had no answers to press: the phone's
    choice card showed none (judge 4, daily 2). Read once per ask, as
    ``GET /dialog`` reads it; the rows given are never changed (copies)."""
    read = read or _screen_prompt
    now = time.time() if now is None else now
    out: List[dict] = []
    for row in rows:
        asking = row.get("asking") if isinstance(row.get("asking"), dict) else None
        pushed = asking.get("dialog") if asking else None
        if (
            not asking
            or not asking.get("select")
            or (isinstance(pushed, dict) and pushed.get("options"))
        ):
            out.append(row)
            continue
        title = str(row.get("title") or "")
        sig = "%s|%s|%s" % (
            asking.get("ts"),
            asking.get("dialog_id"),
            asking.get("seq"),
        )
        with _PROMPT_LOCK:
            hit = _PROMPT_MEMO.get(title)
        body = None
        fresh = (
            hit is not None
            and hit[0] == sig
            and now - hit[1] < (PROMPT_READ_S if hit[2] else PROMPT_RETRY_S)
        )
        if fresh:
            body = hit[2]
        else:
            try:
                body = read(title, row)
            except Exception:  # noqa: BLE001 — an unread prompt says so on its card
                body = None
            if not (
                isinstance(body, dict)
                and body.get("parsed")
                and body.get("kind") == "select"
            ):
                body = None  # another prompt now, or none: the row's word stands
            with _PROMPT_LOCK:
                _PROMPT_MEMO[title] = (sig, now, body)
        if body is not None:
            row = dict(row, asking=dict(asking, dialog=dict(body, kind="select")))
        out.append(row)
    return out


def decisions(session: str = "", *, gaps: Optional[List[str]] = None) -> List[dict]:
    """:func:`build` over the live server's state (internal plan included;
    :func:`public` strips it).

    The list never fails on one source: a source that can't be read gives no
    cards. ``gaps``: when a list, the name of every source that could not be
    read, or whose cards could not be built, is added to it, and
    ``"sessions"`` while the session rows are not published yet
    (:func:`rows_published`). An empty ``gaps`` means the list is complete:
    a card absent from it is not asked any more. A reader that acts on a
    card's absence (a phone's notification cleared, an answer refused as
    gone) must not when ``gaps`` is not empty."""
    from backend.web.core import autopilot as _autopilot
    from backend.web.core import events as _events
    from backend.web.core import outbox as _outbox

    def gap(what: str) -> None:
        if gaps is not None and what not in gaps:
            gaps.append(what)

    if not rows_published():
        gap("sessions")
    rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    try:
        # A queued start that failed is only a placeholder row (core.pending),
        # not in the published sessions: its card (core.decisions_start)
        # reads it from there.
        from backend.web.core import pending as _pending

        titles = {str(r.get("title") or "") for r in rows}
        rows += [
            r
            for r in _pending.rows()
            if r.get("start_failed") and str(r.get("title") or "") not in titles
        ]
    except Exception:  # noqa: BLE001 — the list never fails on one source
        gap("sessions")
    rows = _answered_off(rows)
    try:
        rows = read_prompts(rows)
    except Exception:  # noqa: BLE001 — the cards say a prompt was not read
        pass
    try:
        waiting = _outbox.outbox("all", gaps=gaps)["groups"]["waiting"]
    except Exception:  # noqa: BLE001 — the list never fails on one source
        gap("waiting")
        waiting = []
    if _schedule_failures_in_bell():
        # Settings › New work › Schedule: "Only in the bell". The run still
        # rings the bell and stays a red row in Incoming › Scheduled.
        waiting = [
            w
            for w in waiting
            if not (isinstance(w, dict) and w.get("kind") == "unattended")
        ]
    try:
        from backend.web.core import flights as _flights

        flights = _flights.list_flights(include_finished=False)
    except Exception:  # noqa: BLE001
        gap("flights")
        flights = []
    try:
        from backend.web.addons.todo import review as _review

        reviews = _review.list_cards()
    except Exception:  # noqa: BLE001
        gap("reviews")
        reviews = []
    # The latest route of each session with work to check, finished ones
    # too: the checks it ran go on the card (judge 6 daily 10).
    routes = _latest_routes(c.get("session") for c in reviews if isinstance(c, dict))
    try:
        from backend.web.addons.followup import store as _fstore

        followups = [r for r in _fstore.list_rows() if r.get("status") == "needs_you"]
    except Exception:  # noqa: BLE001
        gap("followups")
        followups = []
    try:
        autopilot = _autopilot.snapshot()
    except Exception:  # noqa: BLE001
        gap("autopilot")
        autopilot = {}
    try:
        from backend.web.core import placement as _placement

        device_asks = _placement.takes_cards()
    except Exception:  # noqa: BLE001
        gap("placement")
        device_asks = []
    try:
        from backend.web.core import memory_episode as _episode

        device_asks = list(device_asks) + _episode.cards()
    except Exception:  # noqa: BLE001
        gap("memory")
        pass
    try:
        from backend.providers import profile_home as _profile_home

        # The inner builder: the public one hides its own error.
        device_asks = list(device_asks) + _profile_home._history_cards(time.time())
    except Exception:  # noqa: BLE001
        gap("history")
        pass
    try:
        from backend.web.core import limit_switch as _limit_switch

        device_asks = list(device_asks) + _limit_switch.cards(gaps=gaps)
    except Exception:  # noqa: BLE001
        gap("limit_switch")
        pass
    try:  # Home's own questions (judge fault 1): core.decisions_home.
        from backend.web.core import decisions_home as _home_cards

        device_asks = list(device_asks) + _home_cards.cards()
    except Exception:  # noqa: BLE001
        gap("home")
    narrow = None
    try:  # Open work's two cards (wave 1.28): core.work_open_cards.
        from backend.web.core import work_open_cards as _work_open_cards

        device_asks = list(device_asks) + _work_open_cards.cards(rows=rows)
        narrow = _work_open_cards.one_card_per_work
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import test_plans as _test_plans

        plans = _test_plans.list_plans()
    except Exception:  # noqa: BLE001
        gap("plans")
        plans = []
    try:
        from backend.web.core import setup_trust as _setup_trust

        trust = [_setup_trust.public(p) for p in _setup_trust.pending_list()]
    except Exception:  # noqa: BLE001 — the rows still carry setup and check
        gap("trust")
        trust = []
    words = button_words()
    gone = dismissed()
    # Two sessions, one file (core.overlap, T-178): one card per project,
    # and the review cards of those sessions say it.
    overlaps: List[dict] = []
    try:
        from backend.web.core import overlap as _overlap

        overlaps = _overlap.current(rows)
        by_title = {str(r.get("title") or ""): r for r in rows}
        ctx = _Ctx(by_title, {}, {}, words, time.time())
        device_asks = list(device_asks) + _overlap.cards(ctx, overlaps, dismissed=gone)
    except Exception:  # noqa: BLE001
        gap("overlap")
        overlaps = []
    try:  # A Start right route whose agent never began (core.start_right).
        from backend.web.core import start_right as _start_right

        ctx = _Ctx(
            {str(r.get("title") or ""): r for r in rows}, {}, {}, words, time.time()
        )
        device_asks = list(device_asks) + _start_right.stalled_cards(
            ctx, flights, dismissed=gone
        )
    except Exception:  # noqa: BLE001
        gap("start_right")
    try:
        carry = _carry.snapshot(rows)
        carry["files"] = _review_files(reviews)
    except Exception:  # noqa: BLE001
        carry = None
    # Projects (core.projects): the project line, "If you don't answer", the
    # in-band order and "Is this the finish line?". Whether a session is a
    # new project is asked on Projects only, never above a decision (judge
    # fault 12).
    hooks: Dict[str, object] = {}
    try:
        from backend.web.core import projects as _projects

        hooks = {
            "finish_lines": _projects.finish_line_asks(),
            "annotate": _projects.annotate_cards,
            "order": _projects.card_order,
        }
    except Exception:  # noqa: BLE001 — the cards go out without them
        gap("projects")

    def answered() -> List[dict]:
        # Your answers, read only when a finished card needs them: a turn
        # that ended at your No says so.
        from backend.web.core import needs_you as _needs_you

        return _needs_you.answers(limit=50)

    delivered: List[dict] = []
    out = build(
        rows,
        waiting,
        now=time.time(),
        words=words,
        flights=flights,
        reviews=reviews,
        followups=followups,
        autopilot=autopilot,
        dismissed=gone,
        session=session,
        cards_in=device_asks,
        plans=plans,
        gaps=gaps,
        routes=routes,
        carry=carry,
        trust=trust,
        # One card: a live check's checklist speaks through live_check.
        narrow=narrow,
        answers=answered,
        delivered=delivered,
        rules=True,
        **hooks,  # type: ignore[arg-type]
    )
    if delivered:
        try:
            from backend.web.core import deliverables as _deliverables

            _deliverables.record(delivered, rows)
        except Exception:  # noqa: BLE001 — the next read records it
            pass
    if overlaps:
        try:
            from backend.web.core import overlap as _overlap

            _overlap.annotate(out, overlaps)
        except Exception:  # noqa: BLE001
            pass
    try:
        # Every card's paragraph (core.decisions_story): what is in hand
        # now, the transcript read behind (a poke redraws when it is in).
        from backend.web.core import decisions_story as _story

        _story.attach(out, {str(r.get("title") or ""): r for r in rows})
    except Exception:  # noqa: BLE001 — a card without its paragraph still shows
        pass
    return out


def _review_files(reviews: Iterable[dict]) -> Dict[str, List[dict]]:
    """``{title: [{path, added, removed}]}``: what each open check card's
    live session changed against its fork point, from core.overlap's memo
    of the session tick (no git when nothing changed since)."""
    from backend.web import server as _srv
    from backend.web.core import overlap as _overlap

    out: Dict[str, List[dict]] = {}
    for c in reviews or ():
        title = str((c or {}).get("session") or "")
        if not title or title in out or not _review_open(c):
            continue
        inst = _srv.ENGINE.instances.get(title)
        if inst is None:
            continue
        try:
            wt = inst.GetWorktreePath() or ""
            got = _overlap.changed(inst, wt) if wt else None
        except Exception:  # noqa: BLE001
            got = None
        if not got:
            continue
        counts = got[2]
        out[title] = [
            {"path": p, "added": a, "removed": r}
            for p, (a, r) in sorted(
                counts.items(), key=lambda kv: (-(kv[1][0] + kv[1][1]), kv[0])
            )
        ][:60]
    return out


# --------------------------------------------------------------------------- #
# "decisions changed": computed on change, never polled
# --------------------------------------------------------------------------- #
EVENT = "decisions.changed"
#: Events come in bursts (a poll diff emits several): one look per burst.
DEBOUNCE_S = 0.5
_WATCH: Dict[str, object] = {"unsub": None, "timer": None, "last": None}
_WATCH_LOCK = threading.Lock()


def fingerprint(cards: List[dict]) -> str:
    """What a reader would redraw for (the age line moves every minute and is
    left out)."""
    parts = [
        [
            c["id"],
            c["band"],
            c["headline"],
            c.get("story") or "",
            (c.get("yes") or {}).get("label"),
            (c.get("no") or {}).get("label"),
        ]
        for c in cards
    ]
    return hashlib.sha1(json.dumps(parts).encode("utf-8")).hexdigest()


def recheck() -> Optional[dict]:
    """Rebuild the list; emit ``decisions.changed`` when it changed. → the
    envelope's data, or None when nothing changed."""
    with _WATCH_LOCK:
        _WATCH["timer"] = None
    try:
        cards = decisions()
    except Exception:  # noqa: BLE001
        return None
    fp = fingerprint(cards)
    with _WATCH_LOCK:
        if fp == _WATCH["last"]:
            return None
        _WATCH["last"] = fp
    data = dict(summary(cards), ids=[c["id"] for c in cards])
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(EVENT, data=data)
    except Exception:  # noqa: BLE001
        pass
    return data


def poke() -> None:
    """Look again soon (one timer per burst)."""
    with _WATCH_LOCK:
        if _WATCH["timer"] is not None:
            return
        t = threading.Timer(DEBOUNCE_S, recheck)
        t.daemon = True
        _WATCH["timer"] = t
    t.start()


def _on_event(env: dict) -> None:
    try:
        if env.get("event") != EVENT:
            poke()
    except Exception:  # noqa: BLE001 — a subscriber never breaks an emit
        pass


def watch() -> None:
    """Tap the event bus and the published rows (idempotent): every change to
    what the list is built from comes through one of them, so the list is
    rebuilt then and only then. The rows, because the bus says nothing of a
    new ask while the server starts, nor of a question that follows another
    (the session's activity reads ``clarify`` throughout)."""
    with _WATCH_LOCK:
        if _WATCH["unsub"] is not None:
            return
    from backend.web.core import events as _events

    off_bus = _events.BUS.subscribe(_on_event)
    off_rows = _events.on_rows_changed(poke)

    def unsub() -> None:
        off_bus()
        off_rows()

    with _WATCH_LOCK:
        _WATCH["unsub"] = unsub


def unwatch() -> None:
    with _WATCH_LOCK:
        unsub = _WATCH["unsub"]
        _WATCH["unsub"] = None
        t = _WATCH["timer"]
        _WATCH["timer"] = None
        _WATCH["last"] = None
    if callable(unsub):
        unsub()
    if isinstance(t, threading.Timer):
        t.cancel()
