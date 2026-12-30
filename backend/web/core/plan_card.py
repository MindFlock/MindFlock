"""The plan card: an agent that wrote a plan and asks whether to start on it.

Claude Code in plan mode ends its planning with a prompt like::

    Ready to code?

    Here is Claude's plan:
    <the plan>

    Would you like to proceed?

    ❯ 1. Yes, and auto-accept edits (shift+tab)
      2. Yes, and manually approve edits
      3. No, keep planning

Read as a permission, that card said "Wants your permission", showed none of
the plan and put "Sure, just this once" on a Yes that really pressed "2. Yes,
and manually approve edits" (docs/qa/1.0-judge-first-time.md, finding 1).
This module reads such a prompt for what it is:

* :func:`is_plan_prompt` — is this dialog a plan waiting for a go? Read from
  the prompt's own words (an option that speaks of planning or of how edits
  are approved, or the "Ready to code?" heading), so every agent and version
  that asks this way is caught, not one layout.
* :func:`choices` — the agent's real choices, each with a ``role``: ``manual``
  (it starts and asks before each edit), ``auto`` (it starts and edits
  without asking), ``bypass`` (it starts and asks nothing at all), ``start``
  (a plain "Yes" that names no mode), ``keep`` (no: keep planning) and
  ``tell`` (an option that takes typed words instead), ``typed`` (typed
  words that also start it: answered in the session only). ``fresh`` marks a
  choice that also clears the planning talk ("Yes, clear context and …").
* :func:`default_choice` — the one Yes presses. The careful one: the person
  approves each edit (``manual``) — OD-10 keeps "Ask before it acts" on —
  else a plain ``start``. A prompt that offers only standing modes (auto,
  bypass) gets NO default: every way to start is a button of its own.
* :func:`screen_plan` — the plan as the agent's screen shows it (the text
  between its "…plan:" lead-in and the question).
* :func:`feed_plan` — the plan as the agent itself handed it over: Claude
  Code's ``ExitPlanMode`` call, which the tool hook writes to the session's
  feed (``kind: "plan"``, providers/_tool_hook_src.py) before the prompt is
  drawn. Only the newest call, still waiting (no ``post`` / ``fail`` for it
  yet) and made before the prompt went up, counts, so an answered plan
  never shows on a new prompt.
* :func:`enrich` — adds ``plan`` to a ``GET /dialog`` body (and the row's
  ``asking.dialog``): ``{"text", "title", "source": "agent"|"screen"|None,
  "found", "cut", "choices"}``. ``found`` false means the plan could not be
  read; every surface then says so and offers to open the session, and
  never pretends.
* :func:`card` — the ``GET /api/decisions`` card (kind ``plan``): "Wants to
  start on this plan", the plan itself, a Yes that names the choice it
  presses, "Keep planning…" (with a note that reaches the agent) and the
  other ways to start one click away.

Nothing here answers a prompt by itself: every answer is a person's click,
pinned to the prompt's id like every other dialog answer.
"""

from __future__ import annotations

import os
import re
import threading
from typing import Callable, Dict, List, Optional, Tuple

__all__ = [
    "ROLES",
    "button_words",
    "card",
    "choices",
    "default_choice",
    "enrich",
    "feed_plan",
    "is_plan_prompt",
    "plan_title",
    "screen_plan",
]

#: The roles a plan prompt's options can have (see the module docstring).
ROLES = ("manual", "start", "auto", "bypass", "keep", "tell", "typed")

#: The hook keeps at most this much of a plan (``_classify``'s cap), and cuts
#: it to the second number when its feed line would be too long.
_HOOK_CAPS = (12000, 1000)

#: How long after the prompt went up the agent's plan call may be (the
#: activity's ``since`` can lead the hook's line by a probe). There is no
#: bound before it: ``since`` moves later when the reading flickers while
#: the same prompt stays up, and a call still waiting is the prompt's own.
_FEED_AFTER_S = 30.0

# --------------------------------------------------------------------------- #
# Is it a plan prompt?
# --------------------------------------------------------------------------- #
_PLAN_WORD = re.compile(r"\bplan(?:s|ning|ned)?\b", re.I)
_EDIT_MODE = re.compile(
    r"\b(?:auto-?accept(?:ing)? edits|manually approve edits|approve (?:each|every) edit)\b",
    re.I,
)
_READY = re.compile(r"\bready to (?:code|implement|start|build)\b", re.I)


def _label(opt: dict) -> str:
    return re.sub(r"\s+", " ", str((opt or {}).get("label") or "")).strip()


def is_plan_prompt(dialog: Optional[dict]) -> bool:
    """True when ``dialog`` (a parsed dialog or a ``GET /dialog`` body) asks
    to start on a plan. A question-tool prompt (``kind: "select"``) never is:
    its answers are the agent's own choices, not a plan's go."""
    if not isinstance(dialog, dict) or dialog.get("kind") == "select":
        return False
    options = [o for o in dialog.get("options") or [] if isinstance(o, dict)]
    if not options:
        return False
    labels = [_label(o) for o in options]
    if any(_PLAN_WORD.search(x) for x in labels):
        return True
    if any(_EDIT_MODE.search(x) for x in labels):
        return True
    words = "%s %s" % (dialog.get("heading") or "", dialog.get("question") or "")
    return bool(_READY.search(words))


# --------------------------------------------------------------------------- #
# The agent's choices
# --------------------------------------------------------------------------- #
def _role(label: str, kind: str) -> str:
    low = label.lower().replace("’", "'")
    if re.search(r"\b(type here|tell \w+ what to change)\b", low) or kind in (
        "text",
        "chat",
    ):
        # Typed words. One that also approves ("Tell Claude what to change
        # and auto-accept edits") starts the work: never read as a No.
        return "typed" if re.search(r"\b(accept|approve|yes|proceed)", low) else "tell"
    if kind == "no" or re.match(r"^(no|keep planning|stay in plan)\b", low):
        return "keep"
    if "bypass" in low or re.search(r"\b(skip|don't ask|dangerously)\b", low):
        return "bypass"
    if re.search(
        r"\bauto-?accept|\baccept edits\b|\bauto mode\b|\bedit without asking", low
    ):
        return "auto"
    if re.search(
        r"\bmanual(ly)?\b|\bapprove (each|every)\b|\bask (me )?(first|each)", low
    ):
        return "manual"
    return "start"


def choices(options) -> List[dict]:
    """``[{key, keys?, label, role, fresh}]`` for a plan prompt's options, in
    the prompt's order. ``keys`` is kept when the parse gave it (a cursor
    driven list): an answer presses exactly what the prompt needs."""
    out: List[dict] = []
    for o in options or []:
        if not isinstance(o, dict) or not o.get("key"):
            continue
        label = _label(o)
        item = {
            "key": str(o.get("key")),
            "label": label,
            "role": _role(label, str(o.get("kind") or "")),
            "fresh": bool(
                re.search(r"\b(clear|new|fresh) (the )?context\b", label, re.I)
            ),
        }
        if o.get("keys"):
            item["keys"] = [str(k) for k in o["keys"]]
        out.append(item)
    return out


def default_choice(items: List[dict]) -> Optional[dict]:
    """The choice Yes presses: the careful one (``manual``: the person
    approves each edit, OD-10), else a plain ``start``; never a standing
    mode, and never one that clears the planning talk when another of the
    same role keeps it. None: the prompt offers only standing modes."""
    for role in ("manual", "start"):
        same = [c for c in items if c["role"] == role]
        if same:
            kept = [c for c in same if not c["fresh"]]
            return (kept or same)[0]
    return None


def _quote(label: str) -> str:
    return "“" + label + "”"


#: Each role's button and what it does, plain in every word set (SPEC §6.2:
#: the effect line never hides what happens).
_ROLE_WORDS: Dict[str, Tuple[str, str]] = {
    "manual": (
        "Start, and ask before each edit",
        "It starts on this plan and asks you before it changes each file",
    ),
    "start": ("Start on this plan", "It starts on this plan"),
    "auto": (
        "Start, and edit without asking",
        "It starts on this plan and changes files without asking you",
    ),
    "bypass": (
        "Start, and never ask",
        "It starts on this plan and runs commands and changes files without asking you",
    ),
    "keep": (
        "Keep planning…",
        "It keeps planning and reads your note",
    ),
    "tell": (
        "Tell it what to change…",
        "It keeps planning with what you type",
    ),
}


def button_words(choice: dict) -> Tuple[str, str]:
    """``(button, effect)`` for one choice: what it does, then the prompt's
    own words it presses ("Sends “2. Yes, and manually approve edits”")."""
    label, effect = _ROLE_WORDS.get(choice.get("role") or "start", _ROLE_WORDS["start"])
    if choice.get("fresh") and choice.get("role") not in ("keep", "tell"):
        label = label.replace("Start", "Start fresh", 1)
        effect += ". It forgets the planning talk and keeps only the plan"
    sent = "%s. %s" % (choice.get("key") or "", choice.get("label") or "")
    return label, "%s. Answers %s" % (effect, _quote(sent.strip(". ")))


# --------------------------------------------------------------------------- #
# The plan's text
# --------------------------------------------------------------------------- #
_LEAD_IN = re.compile(r"\bplan\b[^:]{0,40}:\s*$", re.I)
_BOX_SIDE = re.compile(r"^\s*[│┃║|]\s?|\s?[│┃║|]\s*$")
_BOX_RULE = re.compile(r"^\s*[╭┌╔╰└╚]?[─━═╌┄┈╍┅┉]{3,}[╮┐╗╯┘╝]?\s*$")
_OPTION = re.compile(r"^\s*(?:[❯›>]\s*)?\d+[.)]\s")
_CURSOR_OPTION = re.compile(r"^\s*[❯›]\s*\d+[.)]\s")


def screen_plan(screen: str) -> Optional[str]:
    """The plan the screen shows between its "…plan:" lead-in and the
    question above the prompt's options, boxes and margins taken off; None
    when the screen shows no such lead-in (its top scrolled away, or a
    layout that draws the plan elsewhere). A numbered list inside the plan
    is the plan's: the prompt's options start at the cursor's list."""
    if not screen:
        return None
    from backend.providers import dialogs

    lines = dialogs.normalize_lines(screen)
    cursor = next(
        (i for i in range(len(lines) - 1, -1, -1) if _CURSOR_OPTION.match(lines[i])),
        None,
    )
    if cursor is None:
        return None
    # The options above the cursor's line (the cursor may sit on any one),
    # then the question.
    end = cursor
    while end > 0 and (_OPTION.match(lines[end - 1]) or not lines[end - 1].strip()):
        end -= 1
    if end > 0 and lines[end - 1].strip().endswith("?"):
        end -= 1
    start = None
    for i in range(end - 1, -1, -1):
        if _LEAD_IN.search(lines[i].strip()) and not _OPTION.match(lines[i]):
            start = i + 1
            break
    if start is None:
        return None
    body: List[str] = []
    for line in lines[start:end]:
        if _BOX_RULE.match(line):
            continue
        body.append(_BOX_SIDE.sub("", _BOX_SIDE.sub("", line.rstrip())).rstrip())
    while body and not body[-1].strip():
        body.pop()
    while body and not body[0].strip():
        body.pop(0)
    if not body:
        return None
    margin = min(len(x) - len(x.lstrip()) for x in body if x.strip())
    return "\n".join(x[margin:] for x in body).strip("\n") or None


def plan_title(text: str) -> str:
    """The plan's own title: its first Markdown heading ("# Rate limiter"),
    else "". Without its Markdown marks, and without a leading "Plan:" (the
    headline says "this plan" already)."""
    for line in (text or "").splitlines():
        m = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if m:
            t = re.sub(r"[`*]+", "", m.group(1)).strip()
            t = re.sub(r"^plan\s*[:\-\u2013\u2014]\s*(?=\S)", "", t, flags=re.I)
            return t.strip()[:120]
    return ""


_FEED_MEMO: Dict[str, Tuple[tuple, list]] = {}
_FEED_LOCK = threading.Lock()


def _feed_records(tmux_name: str) -> list:
    """The session's tool-feed records, read again only when the file
    changed (a probe asks for them every few seconds while a prompt is up)."""
    from backend.web.core import code_map as _code_map

    try:
        st = os.stat(_code_map._feed_path(tmux_name))
        sig = (st.st_size, st.st_mtime_ns)
    except OSError:
        return []
    with _FEED_LOCK:
        hit = _FEED_MEMO.get(tmux_name)
        if hit is not None and hit[0] == sig:
            return hit[1]
    recs = _code_map.read_feed(tmux_name, 0.0, 500)
    with _FEED_LOCK:
        if len(_FEED_MEMO) > 256:
            _FEED_MEMO.clear()
        _FEED_MEMO[tmux_name] = (sig, recs)
    return recs


def feed_plan(records, since: float = 0.0) -> Optional[Tuple[str, bool]]:
    """``(text, cut)`` of the plan the agent handed over and is still
    waiting on (its newest ``ExitPlanMode`` call has a ``pre`` and no
    ``post`` or ``fail`` yet), made before ``since`` (when the prompt went
    up; 0 = any time); None when there is none. ``cut``: the hook kept only the
    first part of it."""
    done = set()
    best = None
    for r in records or ():
        if not isinstance(r, dict) or r.get("kind") != "plan":
            continue
        if r.get("ev") in ("post", "fail"):
            if r.get("id"):
                done.add(r.get("id"))
            continue
        if r.get("ev") != "pre":
            continue
        text, ts = r.get("plan"), r.get("ts")
        if not isinstance(text, str) or not text.strip():
            continue
        if isinstance(ts, bool) or not isinstance(ts, (int, float)):
            continue
        if since and ts > since + _FEED_AFTER_S:
            continue
        if best is None or ts >= best["ts"]:
            best = r
    if best is None or (best.get("id") and best.get("id") in done):
        return None
    text = best["plan"]
    return text, len(text) in _HOOK_CAPS


#: Scrollback rows read for a plan whose start scrolled off the screen.
BACK_ROWS = 400
#: A plan prompt's own choices, as they show under a long plan whose top
#: (the prompt's heading with it) scrolled off.
_PLAN_OPTIONS_SEEN = re.compile(
    r"\bkeep planning\b|\b(?:manually approve|auto-accept) edits\b", re.I
)


def options_look_planned(screen: str) -> bool:
    """The visible screen shows a plan prompt's choices: a prompt the cheap
    read could not parse is worth reading from deeper in the scrollback."""
    from backend.providers import dialogs

    return bool(_PLAN_OPTIONS_SEEN.search(dialogs.strip_ansi(screen or "")))


#: The scrollback's reading per session: (prompt id, text or None), so a
#: probe that asks every few seconds reads it once per prompt.
_BACK_MEMO: Dict[str, Tuple[str, Optional[str]]] = {}


def _from_scrollback(
    tmux_name: str, body: dict, more: Callable[[], Optional[str]]
) -> Optional[str]:
    key = str(body.get("id") or "")
    with _FEED_LOCK:
        hit = _BACK_MEMO.get(tmux_name)
    if hit is not None and key and hit[0] == key:
        return hit[1]
    text = screen_plan(more() or "")
    with _FEED_LOCK:
        if len(_BACK_MEMO) > 256:
            _BACK_MEMO.clear()
        _BACK_MEMO[tmux_name] = (key, text)
    return text


def enrich(
    body: Optional[dict],
    screen: str = "",
    tmux_name: str = "",
    since: float = 0.0,
    *,
    records: Optional[Callable[[str], list]] = None,
    more: Optional[Callable[[], Optional[str]]] = None,
) -> Optional[dict]:
    """``body`` (a ``GET /dialog`` body) with ``plan`` added when it is a
    plan prompt; ``body`` itself otherwise. ``more`` gives the screen with
    :data:`BACK_ROWS` of scrollback above it, read (once per prompt) when the
    plan's start scrolled off the screen and the agent left no copy. Never
    raises."""
    try:
        if not isinstance(body, dict) or not body.get("parsed"):
            return body
        if not is_plan_prompt(body):
            return body
        items = choices(body.get("options"))
        text, source, cut = "", None, False
        got = None
        if tmux_name:
            got = feed_plan((records or _feed_records)(tmux_name), since)
        if got is not None:
            text, cut = got
            source = "agent"
        else:
            on_screen = screen_plan(screen)
            if not on_screen and more is not None:
                on_screen = _from_scrollback(tmux_name, body, more)
            if on_screen:
                text, source = on_screen, "screen"
                if len(text) > _HOOK_CAPS[0]:
                    # As long as the hook keeps, and said to be the start.
                    text, cut = text[: _HOOK_CAPS[0]], True
        out = dict(body)
        out["plan"] = {
            "text": text,
            "title": plan_title(text),
            "source": source,
            "found": bool(text.strip()),
            "cut": bool(cut),
            "choices": items,
        }
        return out
    except Exception:  # noqa: BLE001 — a plan we cannot read is a permission
        return body


# --------------------------------------------------------------------------- #
# The card (GET /api/decisions)
# --------------------------------------------------------------------------- #
#: What a card whose plan could not be read says (every surface shows it).
MISSING = (
    "MindFlock could not read the plan. Open the session to read it before you answer."
)
#: What a card whose plan was cut says.
CUT = "This is the start of the plan. Open the session to read all of it."
#: A plan read off the agent's screen.
FROM_SCREEN = "MindFlock copied this plan from the agent's terminal."


def headline(plan: dict) -> str:
    """ "Wants to start on this plan", with the plan's own title."""
    title = (plan or {}).get("title") or ""
    return "Wants to start on this plan" + (": " + title if title else "")


def card(
    ctx,
    *,
    key: str,
    title: str,
    since: float,
    dialog: dict,
    press: Callable[[dict], dict],
    acts: Dict[str, List[dict]],
    details: Optional[dict],
) -> dict:
    """The decisions card for a plan prompt (see the module docstring).
    ``press`` turns a choice into the pinned ``/answer`` call, ``acts``
    already holds ``open``."""
    from backend.web.core import decisions as _d

    plan = dict(dialog.get("plan") or {})
    items = plan.get("choices") or choices(dialog.get("options"))
    starts = [c for c in items if c["role"] not in ("keep", "tell", "typed")]
    keep = next((c for c in items if c["role"] == "keep"), None)
    tell = next((c for c in items if c["role"] == "tell"), None)
    first = default_choice(items)
    yes = no = None
    extras: List[dict] = []
    rows: List[dict] = []
    if first is not None:
        label, effect = button_words(first)
        acts["yes"] = [press(first)]
        yes = _d._yes(label, effect)
    if keep is not None:
        label, effect = button_words(keep)
        acts["no"] = [press(keep), _d._send(title, _d.NOTE, if_note=True)]
        no = _d._no(label, effect + ", then your note", note=True)
    for i, c in enumerate(starts):
        if first is not None and c["key"] == first["key"]:
            continue
        label, effect = button_words(c)
        op = "start_%d" % (i + 1)
        acts[op] = [press(c)]
        if first is None:
            rows.append(
                {"key": str(len(rows) + 1), "label": label, "op": op, "effect": effect}
            )
        else:
            # key: the agent's own number for it (the one its effect
            # quotes), which `mindflock answer --pick` takes.
            extras.append(
                {
                    "label": label,
                    "op": op,
                    "effect": effect,
                    "role": c["role"],
                    "key": c["key"],
                }
            )
    if (tell is not None and keep is None) or any(c["role"] == "typed" for c in items):
        # Typed words go into the prompt's own box, which only the session
        # shows: say so rather than guess how to type into it.
        extras.append(
            {
                "label": "Answer in your own words…",
                "op": "open",
                "effect": "Opens the session, where you type your answer",
            }
        )
    else:
        extras.append({"label": "Open session", "op": "open"})
    plan["choices"] = items
    plan["note"] = (
        MISSING
        if not plan.get("found")
        else (
            CUT
            if plan.get("cut")
            else FROM_SCREEN if plan.get("source") == "screen" else ""
        )
    )
    more = {"plan": plan}
    if rows:
        more["choice"] = {"options": rows, "more": False}
    return _d._card(
        ctx,
        "plan",
        key,
        title,
        since,
        headline(plan),
        "blocked",
        yes=yes,
        no=no,
        acts=acts,
        look_at=None,
        folds=[details],
        extras=extras,
        **more,
    )
