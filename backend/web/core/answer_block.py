"""The one answer block's model: a prompt an agent waits on, as everything a
person needs to answer it without going to the session (w138).

One model, every reader: the web's AnswerBlock (Needs you, the tile, the
corner card, the bell) and the phone's cards draw what :func:`model`
returns — ``GET /api/instances/{t}/dialog`` carries it as ``answer``, and an
ask card in ``/api/decisions`` carries it as ``answer`` too.

    {"shape": "permission" | "edit" | "question" | "plan" | "trust" | "text"
              | "unread",
     "title": "Allow this?" | the question | "Trust this folder?" | …,
     "what": {"command"} | {"tool", "detail"} | {"file", "created"}
             | {"folder"} | {},
     "why": the agent's own reason ("Add redis as a dependency"),
     "where": the session's folder name ("acme-api"),
     "risk": what agreeing changes that the command doesn't say,
     "steps": {"at", "of", "labels", "review"} | None,   # a question's tabs
     "multi": bool, "button": "Next" | "Submit" | None,
     "review": [{"question", "answer"}],
     "reply": bool,                                      # answered by typing
     "answers": [{"n", "key", "keys", "label", "says", "kind", "field",
                  "checked", "pick"}]}

``answers`` are the terminal's own, every one, in its order, with its number
and its full words (``label``); ``says`` is what it does or allows, plainly
("From now on, it runs “uv add” commands in acme-api without asking.").
``kind``: yes · always · no · choice · text · chat · submit · cancel.
``field``: ``why`` (a No that takes words, the box right there) or ``text``
(a question's "Type something else"). Pure: no I/O.
"""

from __future__ import annotations

import os
import re
from typing import Dict, List, Optional

from backend.web.core.command_words import OUTWARD as _OUTWARD
from backend.web.core.command_words import WORST as _WORST
from backend.web.core.command_words import describe, real_command

__all__ = ["command_risk", "grant_words", "key_rule", "model", "real_command"]

_PROCEED_RE = re.compile(
    r"\s*(?:Do you want to [^?]*|Would you like to proceed|Proceed)\?\s*$", re.I
)
_FILE_Q_RE = re.compile(r"^\s*(Edit|Create|Write) file\s+—\s+(.+?)\.\s", re.I)
_TRUST_RE = re.compile(r"\btrust\b", re.I)
_QUITS_RE = re.compile(r"\b(exit|quit|close|leave)\b", re.I)
_SESSION_RE = re.compile(
    r"\b(?:this|the current) (?:session|conversation)\b|\bduring this session\b"
    r"|\bfor this session\b",
    re.I,
)

#: What a command changes that can't be seen from the command alone.
_RISKS = (
    (
        re.compile(
            r"(?<!git\s)\b(?:rm|unlink|shred)\s+\S|\bgit\s+push\b.*\s(?:--force\b|-f\b)"
            r"|\bgit\s+reset\s+--hard\b"
            r"|\bgit\s+clean\s+-\w*f|\bdrop\s+(?:table|database|schema)\b|\btruncate\s+table\b",
            re.I,
        ),
        "That can't be undone.",
    ),
    (re.compile(r"\bgit\s+push\b", re.I), "That sends work off this computer."),
    (
        re.compile(
            r"\b(?:uv|poetry|cargo|yarn|pnpm|bun)\s+add\b|\bnpm\s+(?:i|install|add)\s+\S"
            r"|\bpip3?\s+install\s+(?!-r\b|-e\b|\.)\S|\bgo\s+get\b|\bbrew\s+install\b"
            r"|\bgem\s+install\b",
            re.I,
        ),
        "That adds a new package to the project.",
    ),
)


def command_risk(command: str) -> str:
    """ "That can't be undone." · "That sends work off this computer." ·
    "That adds a new package to the project." · "" for anything else."""
    cmd = real_command(command)
    for rx, line in _RISKS:
        if cmd and rx.search(cmd):
            return line
    return ""


def key_rule(command: str) -> str:
    """How a Yes to ``command`` may be pressed by key, the card's Y and the
    block's numbers alike: "" (a plain key), "outward" (it sends work off this
    computer: Shift with the key) or "careful" (it can't be undone, or it
    changes things beyond this computer, deploy, publish, infrastructure, a
    merge: no key, it is clicked). The command's own reading
    (:mod:`command_words`), worst part first."""
    cmd = real_command(command)
    if not cmd:
        return ""
    if command_risk(cmd) == "That can't be undone.":
        return "careful"
    bad = describe(cmd).get("bad", 0)
    if bad >= _WORST:
        return "careful"
    if bad >= _OUTWARD:
        return "outward"
    return ""


def _flat(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _end(text: str) -> str:
    text = text.strip()
    return text if not text or re.search(r"[.!?…]$", text) else text + "."


def _quoted(items: List[str]) -> str:
    qs = ["“%s”" % i for i in items if i]
    if len(qs) <= 1:
        return "".join(qs)
    return ", ".join(qs[:-1]) + " and " + qs[-1]


def _place(raw: str, folder: str = "", home: str = "") -> str:
    """ "in /home/dev/api" → "api"; a cut path the session's folder starts
    with → that folder's name; else the path as the prompt gave it."""
    p = raw.strip().rstrip(".")
    if not p:
        return ""
    if p.endswith("…"):
        stem = p[:-1]
        cands = [folder]
        if home and folder.startswith(home):
            cands.append("~" + folder[len(home) :])
        if folder and any(c and c.startswith(stem) for c in cands):
            return os.path.basename(folder.rstrip("/"))
        return p
    return os.path.basename(p.rstrip("/")) or p


def grant_words(label: str, folder: str = "", home: str = "") -> str:
    """What a "don't ask again" answer allows, in plain words — exactly what
    its own words say, nothing guessed ("Yes, and don't ask again for uv add
    commands in /home/dev/api" → "From now on, it runs “uv add” commands in
    api without asking.")."""
    text = _flat(label).replace("’", "'")
    low = text.lower()
    until = "Until this session ends, it "
    since = "From now on, it "
    if re.search(r"allow all edits", low):
        return until + "edits any file without asking."
    if re.search(r"accept edits", low):
        return until + "edits files and runs common file commands without asking."
    if re.search(r"\bauto mode\b", low):
        return since + "works in auto mode and stops asking you before it acts."
    m = re.search(r"don'?t ask again for:?\s+(.*)$", text, re.I)
    if not m:
        if _SESSION_RE.search(text):
            return until + "won't ask about this again."
        return since + "won't ask about this again."
    what = m.group(1).strip()
    lw = what.lower()
    if lw.startswith("this command"):
        return since + "runs this exact command without asking."
    if lw.startswith("these files"):
        return since + "changes these files without asking."
    if lw.startswith("file operations"):
        return since + "reads and changes files in this repo without asking."
    starts = re.match(
        r"commands that start with\s+`?([^`]+?)`?(?:\s*\(.*\))?$", what, re.I
    )
    if starts:
        return since + "runs any command that starts with “%s” without asking." % (
            starts.group(1).strip()
        )
    star = re.match(r"(.+?)\s+\*$", what)
    if star:
        return since + "runs anything that starts with “%s” without asking." % (
            star.group(1).strip()
        )
    inside = re.match(r"(.+?)\s+commands\s+in\s+(.+)$", what, re.I)
    if inside:
        names = [n.strip(" '\"`") for n in re.split(r"\s+and\s+", inside.group(1))]
        where = _place(inside.group(2), folder, home)
        tool = len(names) == 1 and " — " in names[0]
        verb = "uses %s in %s" if tool else "runs %s commands in %s"
        return since + (verb % (_quoted(names), where)) + " without asking."
    if _SESSION_RE.search(text):
        return until + "won't ask about this again."
    return since + "won't ask about %s again." % what.rstrip(".")


def _ask_part(question: str) -> str:
    """ "Bash command — Add redis. Do you want to proceed?" → "Add redis"."""
    q = _flat(question)
    if " — " not in q:
        return ""
    return _PROCEED_RE.sub("", q.split(" — ", 1)[1]).strip().rstrip(".")


def _why_of(question: str, command: str) -> str:
    """The agent's reason for a command, or "" when its "reason" is only the
    command again ("python -m pytest -q" under ``python -m pytest -q``): the
    card then says what runs once, not "It says why: <the command>"."""
    why = _ask_part(question)
    same = _flat(why).lower().rstrip(".") == _flat(command).lower().rstrip(".")
    return "" if why and same else why


#: The mark an agent puts on the answer it would pick itself ("Postgres
#: (Recommended)"): the whole parenthesis, at the end, nothing else in it.
_PICK_RE = re.compile(r"\s*\((?:recommended|suggested)\)\s*$", re.I)


def _answer(o: dict, says: str, kind: str, field: Optional[str] = None) -> dict:
    label = _flat(o.get("label"))
    pick = kind == "choice" and bool(_PICK_RE.search(label))
    return {
        "n": str(o.get("key") or ""),
        "key": str(o.get("key") or ""),
        "keys": list(o.get("keys") or []) or [str(o.get("key") or "")],
        "label": _PICK_RE.sub("", label) if pick else label,
        "says": says,
        "kind": kind,
        "field": field,
        "checked": o.get("checked") if isinstance(o.get("checked"), bool) else None,
        # The agent's own pick (w152): the card marks it.
        "pick": pick,
    }


def _base(shape: str, title: str) -> dict:
    return {
        "shape": shape,
        "title": title,
        "what": {},
        "why": "",
        "where": "",
        "risk": "",
        "care": "",
        "steps": None,
        "multi": False,
        "button": None,
        "review": [],
        "reply": False,
        "answers": [],
    }


def _keeps_planning(label: str) -> bool:
    """A plan's No: "No, keep planning", or claude 2.1.358's "Tell Claude
    what to change". It starts nothing; it takes words."""
    low = label.lower()
    return "keep planning" in low or "what to change" in low


def _plan_says(label: str) -> str:
    low = label.lower()
    if _keeps_planning(label):
        return "It keeps planning. Say what to change."
    if "clear context" in low or "fresh" in low:
        return "Starts on a fresh context (the planning talk is cleared) and edits without asking."
    if "bypass" in low:
        return "Starts and asks nothing at all."
    if "auto" in low:
        return "Starts and edits files without asking."
    if "manual" in low:
        return "Starts and asks before each edit."
    return "Starts."


def _question(d: dict) -> dict:
    steps = d.get("steps") if isinstance(d.get("steps"), list) else []
    asks = [s for s in steps if isinstance(s, dict) and not s.get("submit")]
    at = int(d.get("step") or 0)
    review = bool(steps) and at < len(steps) and bool(steps[at].get("submit"))
    m = _base("question", "Check your answers" if review else _flat(d.get("question")))
    if len(asks) > 1 or review:
        m["steps"] = {
            "at": min(at + 1, len(asks)),
            "of": len(asks),
            "labels": [_flat(s.get("label")) for s in asks],
            "review": review,
        }
    m["multi"] = bool(d.get("multi"))
    m["button"] = d.get("button") or None
    m["review"] = [
        {"question": _flat(r.get("question")), "answer": _flat(r.get("answer"))}
        for r in d.get("review") or []
        if isinstance(r, dict)
    ]
    out = []
    for o in d.get("options") or []:
        kind = str(o.get("kind") or "")
        if review:
            if kind == "yes":
                out.append(_answer(o, "Sends these answers.", "submit"))
            else:
                out.append(_answer(o, "Sends nothing; it asks again.", "cancel"))
        elif kind == "text":
            a = _answer(o, "", "text", "text")
            a["label"] = "Type something else"
            out.append(a)
        elif kind == "chat":
            out.append(
                _answer(o, "It stops asking and talks it over with you.", "chat")
            )
        else:
            out.append(_answer(o, _flat(o.get("desc")), "choice"))
    m["answers"] = out
    return m


def model(
    dialog: Optional[dict],
    *,
    folder: str = "",
    home: str = "",
    where: str = "",
) -> dict:
    """The block for ``dialog`` (a ``GET …/dialog`` body). ``folder``: the
    session's folder (a grant's cut path is matched to it, and it is where a
    command runs); ``home``: the home folder, for a path given as "~/…";
    ``where``: what to call the place it runs (the repo's name), else the
    folder's name."""
    d = dialog if isinstance(dialog, dict) else {}
    home = home or os.path.expanduser("~")
    where = where or os.path.basename(str(folder or "").rstrip("/"))
    question = _flat(d.get("question"))
    if d.get("kind") == "question":
        m = _base("text", question)
        m["reply"] = True
        m["where"] = where
        return m
    options = [o for o in d.get("options") or [] if isinstance(o, dict)]
    if not d.get("parsed") or not options:
        m = _base("unread", question)
        m["where"] = where
        return m
    if d.get("kind") == "select":
        m = _question(d)
        m["where"] = where
        return m
    yes = next((o for o in options if o.get("kind") == "yes"), None)
    no = next((o for o in options if o.get("kind") == "no"), None)
    if d.get("plan") or any(_keeps_planning(_flat(o.get("label"))) for o in options):
        m = _base("plan", "Start on this plan?")
        plan = d.get("plan") if isinstance(d.get("plan"), dict) else {}
        if plan.get("text"):
            m["what"] = {
                "plan": str(plan.get("text")),
                "plan_title": _flat(plan.get("title")),
            }
        m["answers"] = [
            _answer(
                o,
                _plan_says(_flat(o.get("label"))),
                str(o.get("kind") or "choice"),
                "why" if _keeps_planning(_flat(o.get("label"))) else None,
            )
            for o in options
        ]
        m["where"] = where
        return m
    heading = "%s %s" % (d.get("heading") or "", question)
    if _TRUST_RE.search(heading) or (yes and _TRUST_RE.search(_flat(yes.get("label")))):
        m = _base("trust", "Trust this folder?")
        spot = _ask_part(question.split(".")[0] + ". ") or str(folder or "")
        m["what"] = {"folder": spot.split(". ")[0].strip()}
        out = []
        for o in options:
            if o.get("kind") == "yes":
                out.append(
                    _answer(
                        o,
                        "It works in this folder and won't ask about it again.",
                        "yes",
                    )
                )
            elif _QUITS_RE.search(_flat(o.get("label"))):
                out.append(
                    _answer(o, "The agent quits. The session and its work stay.", "no")
                )
            else:
                out.append(
                    _answer(
                        o,
                        "It does not work here and reads what you write.",
                        "no",
                        "why",
                    )
                )
        m["answers"] = out
        m["where"] = where
        return m
    command = real_command(d.get("command"))
    fm = _FILE_Q_RE.match(question)
    file = str(d.get("detail") or "").strip() if not command and d.get("detail") else ""
    if not file and fm and not command:
        file = fm.group(2).strip()
    created = bool(fm and fm.group(1).lower() in ("create", "write"))
    if file:
        m = _base("edit", "Allow this new file?" if created else "Allow this edit?")
        m["what"] = {"file": file, "created": created}
        once, not_it = (
            ("Creates this one file.", "It does not create it.")
            if created
            else ("Makes this one change.", "It does not make the change.")
        )
    else:
        m = _base("permission", "Allow this?")
        tool = " — " in command or question.lower().startswith("tool use")
        if tool and " · " in command:
            name = command.split(" · ", 1)[1].strip()
        else:
            name = command
        if tool:
            m["what"] = {"tool": name, "detail": _ask_part(question)}
            once, not_it = "Lets it do this once.", "It does not do it."
        else:
            m["what"] = {"command": command} if command else {"detail": question}
            m["why"] = _why_of(question, command)
            once, not_it = "Runs this one command.", "It does not run it."
        m["risk"] = command_risk(command)
        m["care"] = key_rule(command) if not tool else ""
    out = []
    for o in options:
        kind = str(o.get("kind") or "")
        if kind == "yes":
            out.append(_answer(o, once, "yes"))
        elif kind == "always":
            out.append(
                _answer(o, grant_words(_flat(o.get("label")), folder, home), "always")
            )
        elif kind == "no":
            out.append(
                _answer(
                    o,
                    not_it + " Say what to do instead, or leave the box empty.",
                    "no",
                    "why",
                )
            )
        else:
            out.append(_answer(o, "", kind or "choice"))
    m["answers"] = out
    m["where"] = where
    return m


def pending_change(blocks: List[dict]) -> Optional[Dict[str, object]]:
    """The edit an agent asks to make now: the newest ``edit`` block of its
    transcript (core.transcript_blocks) that has no result yet →
    ``{path, created, hunks, more_lines}``, or None."""
    done = {b.get("id") for b in blocks if b.get("kind") == "tool_result"}
    for b in reversed(blocks):
        if b.get("kind") != "edit":
            continue
        if b.get("id") in done:
            return None
        return {
            "path": str(b.get("path") or ""),
            "created": bool(b.get("created")),
            "hunks": list(b.get("hunks") or []),
            "more_lines": int(b.get("more_lines") or 0),
        }
    return None
