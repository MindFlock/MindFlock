"""What becomes a Needs you card (w200 "What becomes a Needs you card").

A card is an interruption. This module holds the two rules that keep
things OFF the list; core.decisions applies them in ``build``:

* :data:`HOUSEKEEPING`: asks about MindFlock itself are never cards. Each
  stays where its thing lives (Settings, the computer's row, the to-do,
  the project), and nothing happens until someone answers it there:
  ``device_takes`` (can this computer take sessions), ``memory_move`` and
  ``memory`` (move or rest sessions for memory), ``share_history`` (share
  an account's history), ``approval`` (confirm a to-do an agent ticked),
  ``finish_line`` (is this the project's finish line).
* :func:`review_passed`: finished work that passed is not a card. It is
  recorded as a deliverable (core.deliverables) and its check card's
  verdict stays ``open``. Finished work is a card only when UNSURE: a check
  failed, or none ran, or one still runs, or an agent's claim has no proof;
  a reviewing agent found a problem, could not tell, or was stopped; the
  worker reported itself failed or blocked; or it changed far more than
  was asked (:func:`too_big`). A "changed, not committed" card (kind
  ``finished``) has no checks at all, so it stays a card.
"""

from __future__ import annotations

import re
from typing import Iterable, List, Optional, Tuple

#: Card kinds that are housekeeping about MindFlock itself, asked without
#: the person choosing to be asked: never cards. Each has its own place
#: where it is answered (tests/unit/test_card_rules.py names them). Not
#: here: memory_move (the person set auto-move to "ask": their own stop),
#: account_switch (their "ask" on a pool), approval (an agent asks to do
#: something outward once: only the person can say yes).
HOUSEKEEPING = frozenset(
    {
        "device_takes",
        "memory",
        "share_history",
        "finish_line",
    }
)

#: "Far more than was asked": more files than this many times the files
#: the task names…
FILES_TIMES = 3
#: …or, when the task names no file, more lines changed (added + removed)
#: than this generous bound.
LINES_BOUND = 1500

#: A worker's own report that says it did not finish.
_REPORT_UNSURE = frozenset({"failed", "blocked", "partial", "error"})
#: A reviewing agent's report that says all is well.
_CHECK_FINE = frozenset({"", "done", "ok", "passed", "success", "succeeded"})

#: A file the task names: a path with a folder, or a name with an extension
#: (``src/export.py``, ``README.md``); not a URL, a version or a number.
_FILE_RX = re.compile(
    r"(?<![\w/.:-])((?:[\w.-]+/)+[\w.-]+|[\w-]+\.[A-Za-z][A-Za-z0-9]{0,7})(?![\w/])"
)


def named_files(task: str) -> List[str]:
    """The files ``task`` names, each once, in order."""
    out: List[str] = []
    for m in _FILE_RX.finditer(str(task or "")):
        f = m.group(1).rstrip(".")
        if "://" in f or re.fullmatch(r"[\d.]+", f) or f in out:
            continue
        out.append(f)
    return out


def too_big(task: str, diff: Optional[dict]) -> bool:
    """Whether the work changed far more than ``task`` asked: more than
    :data:`FILES_TIMES` × the files the task names, or, when it names
    none, more than :data:`LINES_BOUND` lines."""
    d = diff if isinstance(diff, dict) else {}
    try:
        files = int(d.get("files") or 0)
        lines = int(d.get("added") or 0) + int(d.get("removed") or 0)
    except (TypeError, ValueError):
        return True
    named = named_files(task)
    if named:
        return files > FILES_TIMES * len(named)
    return lines > LINES_BOUND


def review_passed(
    card: dict, checks: List[dict], files: Iterable[str] = ()
) -> Tuple[bool, str]:
    """Whether the check card ``card`` (``addons/todo/review``'s) passed,
    with ``checks`` its checks as core.decisions reads them
    (``_review_checks``: ``passed`` True, False or None, ``running``) and
    ``files`` the paths its change touched, when known →
    ``(passed, why not)``. Only an open card is asked."""
    verdict = card.get("verdict") if isinstance(card.get("verdict"), dict) else {}
    if verdict.get("half"):
        return False, "it stopped half way"
    if not checks:
        return False, "no check ran"
    if any(k.get("passed") is False for k in checks):
        return False, "a check failed"
    if any(k.get("running") for k in checks):
        return False, "a check still runs"
    if any(k.get("passed") is None for k in checks):
        return False, "a check did not run or has no proof"
    chk = card.get("check") if isinstance(card.get("check"), dict) else {}
    if chk.get("state") == "stopped":
        return False, "the reviewing agent was stopped"
    if chk.get("state") == "done" and str(chk.get("status") or "").lower() not in (
        _CHECK_FINE
    ):
        return False, "the reviewing agent found a problem or could not tell"
    rep = card.get("report") if isinstance(card.get("report"), dict) else {}
    if str(rep.get("status") or "").lower() in _REPORT_UNSURE:
        return False, "the worker reported it did not finish"
    if too_big(str(card.get("title") or ""), card.get("diff")):
        return False, "it changed far more than was asked"
    if files:
        from backend.web.core import danger_list as _danger_list

        hit = _danger_list.files_on_list(files)
        if hit:
            return False, "it touches the danger list: %s" % hit
    return True, ""
