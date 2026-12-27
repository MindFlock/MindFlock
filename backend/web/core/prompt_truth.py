"""Button words that say what a prompt's answer really does.

A permission card's words ("Sure, just this once", "No thanks…", "Allow
always") fit most prompts, and lie on some. Checked against every prompt the
repository has recorded (``tests/unit/test_card_words_match.py``), two kinds
of answer said something else than what they pressed:

* **A folder-trust gate** ("Do you trust the files in this folder?", Claude
  Code's "Quick safety check", Codex's "Trust this folder?"). Its Yes is not
  "just this once": the agent remembers the folder. Its No is not "No, and
  tell it why": it quits the agent, so a note would reach nobody.
* **A grant that lasts the session** ("Yes, allow all edits during this
  session", "… always allow in this conversation"), shown as "Allow always".

The words here are plain in every word set (SPEC §6.2: the effect line never
hides what happens) and end by quoting the prompt's own option, so what the
button says and what it sends can be compared by anyone.
"""

from __future__ import annotations

import re
from typing import Optional, Tuple

__all__ = ["always_words", "is_trust", "quote_option", "trust_words"]

_TRUST = re.compile(r"\btrust\b", re.I)
_QUITS = re.compile(r"\b(exit|quit|close|leave)\b", re.I)
_SESSION = re.compile(r"\b(?:this|the current) (?:session|conversation)\b", re.I)


def quote_option(opt: Optional[dict]) -> str:
    """ "Answers “2. Yes, and don't ask again”" — the option it presses."""
    if not opt:
        return ""
    label = re.sub(r"\s+", " ", str(opt.get("label") or "")).strip()
    key = str(opt.get("key") or "")
    said = ("%s. %s" % (key, label)) if key and key.isdigit() else label
    return "Answers “%s”" % said


def is_trust(dialog: Optional[dict], yes_opt: Optional[dict]) -> bool:
    """A folder-trust gate: its question or its Yes speaks of trust."""
    words = "%s %s %s" % (
        (dialog or {}).get("heading") or "",
        (dialog or {}).get("question") or "",
        (yes_opt or {}).get("label") or "",
    )
    return bool(_TRUST.search(words))


def trust_words(yes_opt: dict, no_opt: dict) -> Tuple[str, str, str, str, bool]:
    """``(yes, yes_effect, no, no_effect, no_takes_a_note)`` for a trust
    gate. A No that quits the agent takes no note: nobody would read it."""
    yes = "Trust this folder"
    yes_effect = (
        "It works in this folder and won't ask about it again. " + quote_option(yes_opt)
    )
    if _QUITS.search(str(no_opt.get("label") or "")):
        return (
            yes,
            yes_effect,
            "Quit",
            "The agent quits. The session and its work stay. " + quote_option(no_opt),
            False,
        )
    return (
        yes,
        yes_effect,
        "Don't trust it…",
        "It does not work here and reads your note. " + quote_option(no_opt),
        True,
    )


def always_words(opt: dict) -> Tuple[str, str]:
    """``(label, effect)`` for a prompt's standing approval: "Allow for this
    session" when the prompt says it lasts the session, else "Allow always"."""
    label = str(opt.get("label") or "")
    if _SESSION.search(label):
        return (
            "Allow for this session",
            "It won't ask for this again this session. " + quote_option(opt),
        )
    return "Allow always", "It won't ask for this again. " + quote_option(opt)
