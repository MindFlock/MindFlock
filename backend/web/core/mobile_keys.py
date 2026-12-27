"""The phone's agent-aware keys: what a key MEANS for this session's CLI.

The phone's key bar (``backend/web/static/mobile-keys.js``) shows a row of
"smart keys" above its plain keys: **Stop** while the agent works, and — when
the agent shows a dialog — that dialog's own options (Yes / Always / No, or a
question's choices). Each one says its meaning first and its key second
("Stop, sends Esc"), the way the CLI itself would have to be answered.

Nothing here knows a CLI by name. The key for each meaning comes from the
provider's own data:

* **Stop** is the key the CLI's in-flight status line names — the
  ``working_pane_patterns`` a provider declares for the activity poller
  ("esc to interrupt", "(Ctrl+C to interrupt)", "Esc cancels turn"). A
  provider that declares no such hint gets Escape, the key MindFlock's voice
  "interrupt" already presses in every session (``voice_router``), marked
  ``declared: false`` so the phone can say so.
* **A dialog's options** are the provider's parse of its screen (``GET
  /dialog``, :mod:`backend.providers.dialogs`): each option's ``key`` (or its
  ``keys`` for a cursor-driven list), answered through ``POST /answer`` pinned
  to the dialog's id, exactly as the desktop answer strip and the MCP's
  ``answer_prompt`` do.

Pure: :func:`key_map` takes the session's program and its dialog (or None)
and returns the map ``GET /api/instances/{title}/keys`` serves::

    {"provider": "claude",
     "stop": {"meaning": "Stop", "keys": ["Escape"], "bytes": "\\u001b",
              "hint": "Esc", "declared": true},
     "dialog": {"id", "kind", "question", "command", "multi", "seq"?} | null,
     "keys": [{"id": "stop", "meaning": "Stop", "hint": "Esc",
               "keys": ["Escape"], "bytes": "\\u001b", "send": "pty"},
              {"id": "opt:1", "meaning": "Yes", "label": "Yes",
               "kind": "yes", "keys": ["1"], "hint": "1",
               "send": "answer"}, ...]}

``send`` says how the phone delivers it: ``pty`` writes ``bytes`` to the
agent's terminal socket (a turn in flight, no dialog); ``answer`` posts
``keys`` to ``/answer`` with ``dialog.id`` as ``dialog_id`` (and
``dialog.seq``, the ask's number, as ``seq`` when the server numbered it).
The question, the command and the number are also what the phone's answer
guard knows the dialog by (the desktop's ``deckHold.dialogFace``).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

#: The interrupt keys a status-line hint can name: tmux key name, the bytes
#: the terminal socket writes, and how the phone writes it on the key.
_INTERRUPTS: Dict[str, Dict[str, str]] = {
    "esc": {"tmux": "Escape", "bytes": "\x1b", "hint": "Esc"},
    "ctrl+c": {"tmux": "C-c", "bytes": "\x03", "hint": "Ctrl+C"},
}
#: The fallback when a provider names no interrupt key: Escape, the key the
#: voice "interrupt" presses in every session.
_DEFAULT_INTERRUPT = "esc"

#: Option kinds (:mod:`backend.providers.dialogs`) → the word a permission
#: dialog's key says. A question (``kind: "select"``) keeps its own labels.
_KIND_WORDS = {"yes": "Yes", "always": "Always", "no": "No"}

#: tmux key names → how a key is written on the phone.
_KEY_GLYPHS = {
    "Enter": "Enter",
    "Escape": "Esc",
    "Up": "\u2191",
    "Down": "\u2193",
    "Left": "\u2190",
    "Right": "\u2192",
    "Tab": "Tab",
    "BTab": "Shift+Tab",
    "Space": "Space",
}

#: A smart key's meaning is a word or two; longer labels are cut here (the
#: whole label rides along for the key's accessible name).
MAX_MEANING_CHARS = 28
#: Most option keys one map carries (a question can list many).
MAX_OPTIONS = 9


def _pattern_text(pattern: str) -> str:
    """A status-line regex read back as the words it matches, lower-case:
    ``(?i)esc\\s+interrupt`` → ``esc interrupt``, ``\\(Ctrl\\+C to
    interrupt\\)`` → ``(ctrl+c to interrupt)``."""
    s = re.sub(r"\(\?[a-zA-Z]+\)", "", str(pattern or ""))
    s = re.sub(r"\\[sS][+*?]?|\.\{\d*,?\d*\}|\.[+*?]", " ", s)
    s = s.replace("\\b", "")
    s = re.sub(r"\\(.)", r"\1", s)
    return re.sub(r"\s+", " ", s).strip().lower()


_KEY_WORD = re.compile(r"(?<![a-z])(esc|escape|ctrl\s*\+\s*c|ctrl-c|\^c)(?![a-z])")


def interrupt_key(working_patterns) -> Dict[str, Any]:
    """The Stop key from a provider's working-status hints:
    ``{"meaning", "keys", "bytes", "hint", "declared"}``."""
    for pat in working_patterns or ():
        m = _KEY_WORD.search(_pattern_text(pat))
        if not m:
            continue
        word = m.group(1).replace(" ", "")
        name = "esc" if word.startswith("esc") else "ctrl+c"
        k = _INTERRUPTS[name]
        return {
            "meaning": "Stop",
            "keys": [k["tmux"]],
            "bytes": k["bytes"],
            "hint": k["hint"],
            "declared": True,
        }
    k = _INTERRUPTS[_DEFAULT_INTERRUPT]
    return {
        "meaning": "Stop",
        "keys": [k["tmux"]],
        "bytes": k["bytes"],
        "hint": k["hint"],
        "declared": False,
    }


def key_hint(keys) -> str:
    """tmux key names as the phone writes them: ``["Down", "Enter"]`` →
    ``"↓ Enter"``."""
    return " ".join(_KEY_GLYPHS.get(str(k), str(k)) for k in keys or ())


def _clip(text: str, limit: int = MAX_MEANING_CHARS) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rstrip(" ,;:-")
    return cut + "\u2026"


def _meaning(opt: dict, select: bool) -> str:
    """What an option's key says: the kind's word for a permission dialog
    (its labels are sentences: "Yes, and don't ask again for …"), the
    option's own label for a question's choice."""
    kind = str(opt.get("kind") or "")
    if not select and kind in _KIND_WORDS:
        return _KIND_WORDS[kind]
    # "1. Yes" / "Yes, allow" — the label's first clause reads best.
    label = str(opt.get("label") or "").strip()
    if not select:
        label = label.split(",")[0].split(" (")[0]
    return _clip(label) or str(opt.get("key") or "")


def _option_keys(dialog: dict) -> List[dict]:
    """The dialog's options as smart keys (``send: "answer"``). A question's
    free-text row ("Type something") needs words, not a key: left out."""
    select = str(dialog.get("kind") or "") == "select"
    out: List[dict] = []
    for opt in dialog.get("options") or ():
        if not isinstance(opt, dict) or not opt.get("key"):
            continue
        if str(opt.get("kind") or "") == "text":
            continue
        keys = [str(k) for k in (opt.get("keys") or ()) if k] or [str(opt["key"])]
        out.append(
            {
                "id": "opt:%s" % opt["key"],
                "meaning": _meaning(opt, select),
                "label": str(opt.get("label") or ""),
                "kind": str(opt.get("kind") or "other"),
                "keys": keys,
                "hint": key_hint(keys),
                "send": "answer",
            }
        )
        if len(out) >= MAX_OPTIONS:
            break
    return out


def key_map(program: str, dialog: Optional[dict] = None) -> Dict[str, Any]:
    """The smart-key map for a session running ``program`` that shows
    ``dialog`` (``GET /dialog``'s body) or nothing. Never raises."""
    name = ""
    patterns: tuple = ()
    try:
        from backend import providers

        prov = providers.resolve(program or "")
        name = getattr(prov, "name", "") or ""
        patterns = tuple(prov.working_pane_patterns() or ())
    except Exception:  # noqa: BLE001 — an unknown CLI still gets a Stop key
        pass
    stop = interrupt_key(patterns)
    keys: List[dict] = []
    dlg = None
    if isinstance(dialog, dict) and dialog.get("parsed") and dialog.get("id"):
        opts = _option_keys(dialog)
        if opts:
            dlg = {
                "id": str(dialog.get("id")),
                "kind": str(dialog.get("kind") or "dialog"),
                "question": str(dialog.get("question") or ""),
                "command": str(dialog.get("command") or ""),
                "multi": bool(dialog.get("multi")),
            }
            if isinstance(dialog.get("seq"), int) and not isinstance(
                dialog.get("seq"), bool
            ):
                dlg["seq"] = dialog["seq"]
            keys = opts
    if dlg is None:
        keys = [dict(stop, id="stop", send="pty")]
    return {"provider": name, "stop": stop, "dialog": dlg, "keys": keys}
