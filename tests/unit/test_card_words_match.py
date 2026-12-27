"""Every button on a prompt's card says what it really presses.

For every prompt the repository has recorded (``tests/unit/data/dialogs``:
Claude Code, Codex, aider, Antigravity, Cline, Copilot, goose, opencode),
the screen goes through its provider's parser, ``GET /dialog``'s body and
``GET /api/decisions``' card builder, in each word set. Then each button that
presses one of the prompt's options is held to its words:

* "Sure, just this once" (any set) presses a ONE-TIME yes: not a standing
  approval, not a plan's start, not a folder's trust.
* "No thanks…" (any set) presses the prompt's No, and that No does not quit
  the agent (its note would reach nobody).
* "Allow always" presses a standing approval that is not limited to the
  session; "Allow for this session" one that is.
* "Trust this folder" / "Quit" press a trust gate's Yes / its quitting No.
* A plan's buttons press the option of the role they name.
* A choice's rows press the option they are named after.
* An effect line that quotes the prompt ("Answers “2. Yes, …”") quotes the
  option the button really presses.

Any other words on a button that presses a key fail the test: a new kind of
prompt has to say what its buttons do here first. (Judge finding 1 of
docs/qa/1.0-judge-first-time.md: the plan card's "Sure, just this once"
pressed "2. Yes, and manually approve edits".)
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend import providers
from backend.providers import dialogs
from backend.web.core import decisions as D
from backend.web.core import outbox
from backend.web.core import plan_card as P
from backend.web.core import prompt_truth as T

DATA = Path(__file__).parent / "data" / "dialogs"
#: A fixture's name starts with its provider (``claude2`` and ``codex164`` are
#: newer layouts of the same CLI).
PROVIDER_OF = {"claude2": "claude", "codex164": "codex"}
NOW = 500_000.0
SCREENS = sorted(p.name[: -len(".screen.txt")] for p in DATA.glob("*.screen.txt"))

ONCE = {D.BUTTON_WORDS["permission"][s][0] for s in D.WORD_SETS}
NO = {D.BUTTON_WORDS["permission"][s][1] for s in D.WORD_SETS}
PLAN_ROLE_OF = {P._ROLE_WORDS[r][0]: r for r in P._ROLE_WORDS}
STANDING = tuple(dialogs._ALWAYS_HINTS) + ("trust",)
SESSION = re.compile(r"\b(?:this|the current) (?:session|conversation)\b", re.I)
QUITS = re.compile(r"\b(exit|quit)\b", re.I)


def _body(name: str) -> dict:
    prefix = name.split("_")[0]
    screen = (DATA / ("%s.screen.txt" % name)).read_text(encoding="utf-8")
    parsed = providers.resolve(PROVIDER_OF.get(prefix, prefix)).parse_dialog(screen)
    return P.enrich(dialogs.describe(parsed, screen), screen)


def _card(body: dict, words: str) -> dict:
    asking = {
        "kind": "dialog",
        "ts": NOW - 5,
        "seq": 1,
        "dialog": dict(body, kind=body.get("kind") or "dialog"),
    }
    if body.get("kind") == "select":
        asking["select"] = True
    row = {
        "title": "t",
        "repo": "/src/r",
        "branch": "b",
        "provider": "claude",
        "program": "claude",
        "status": "running",
        "started": True,
        "activity": "clarify",
        "activity_since": NOW - 5,
        "asking": asking,
    }
    waiting = outbox.build([row], [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    [card] = D.build([row], waiting, now=NOW, words=words)
    return card


def _buttons(card: dict):
    """``(label, effect, op)`` for every button of the card."""
    for b in (card.get("yes"), card.get("no")):
        if b:
            yield b["label"], b.get("effect") or "", b["op"]
    for x in card.get("extras") or []:
        yield x["label"], x.get("effect") or "", x["op"]
    for r in (card.get("choice") or {}).get("options") or []:
        yield r["label"], r.get("effect") or "", r["op"]


def _pressed(card: dict, op: str, body: dict):
    """The option ``op`` presses, or None when it presses no option."""
    for call in D.acts(card, op) or []:
        keys = (call.get("json") or {}).get("keys")
        if not keys:
            continue
        for o in body["options"]:
            if [str(k) for k in (o.get("keys") or [o["key"]])] == keys:
                return o
        raise AssertionError("%s presses %s, no option of the prompt" % (op, keys))
    return None


def _agrees(label: str, opt: dict, body: dict, card: dict) -> bool:
    text = opt["label"].lower().replace("’", "'")
    kind = opt["kind"]
    trust = T.is_trust(body, opt if kind == "yes" else None)
    if card["kind"] == "plan":
        if label in PLAN_ROLE_OF or label.startswith("Start fresh"):
            role = PLAN_ROLE_OF.get(label.replace("Start fresh", "Start", 1))
            match = [c for c in body["plan"]["choices"] if c["key"] == opt["key"]]
            return bool(match) and match[0]["role"] == role
        return False
    if label in ONCE:
        return kind == "yes" and not trust and not any(h in text for h in STANDING)
    if label in NO:
        return kind == "no" and not QUITS.search(text)
    if label == "Allow always":
        return kind == "always" and not SESSION.search(text)
    if label == "Allow for this session":
        return kind == "always" and bool(SESSION.search(text))
    if label == "Trust this folder":
        return kind == "yes" and trust
    if label == "Quit":
        return kind == "no" and bool(QUITS.search(text))
    if card["kind"] == "choice":
        return label == opt["label"]
    return False


CASES = [(name, words) for name in SCREENS for words in D.WORD_SETS]


@pytest.mark.parametrize("name, words", CASES)
def test_every_button_says_what_it_presses(name, words):
    body = _body(name)
    if not body.get("parsed"):
        pytest.skip("not a live prompt: no buttons")
    card = _card(body, words)
    for label, effect, op in _buttons(card):
        opt = _pressed(card, op, body)
        if opt is None:
            continue
        assert _agrees(label, opt, body, card), "%s: “%s” presses “%s. %s” (%s)" % (
            name,
            label,
            opt["key"],
            opt["label"],
            opt["kind"],
        )
        quoted = re.search(r"Answers “(.+)”", effect)
        if quoted:
            said = quoted.group(1)
            assert said in (opt["label"], "%s. %s" % (opt["key"], opt["label"])), (
                name,
                label,
                said,
            )


def test_the_recorded_prompts_cover_every_provider_and_the_cases_that_lied():
    prefixes = {n.split("_")[0] for n in SCREENS}
    assert {
        "claude",
        "claude2",
        "codex",
        "aider",
        "antigravity",
        "cline",
        "copilot",
        "goose",
        "opencode",
    } <= prefixes
    kinds = {}
    for name in (
        "claude_plan",
        "claude_trust_folder",
        "codex_trust",
        "claude_edit_file",
    ):
        card = _card(_body(name), "friendly")
        kinds[name] = (card["kind"], card["yes"]["label"], card["no"]["label"])
    assert kinds == {
        "claude_plan": ("plan", "Start, and ask before each edit", "Keep planning…"),
        "claude_trust_folder": ("permission", "Trust this folder", "Quit"),
        "codex_trust": ("permission", "Trust this folder", "Quit"),
        "claude_edit_file": ("permission", "Sure, just this once", "No thanks…"),
    }
    edit = _card(_body("claude_edit_file"), "friendly")
    assert [x["label"] for x in edit["extras"]] == [
        "Allow for this session",
        "Open session",
    ]


def test_a_no_that_quits_the_agent_takes_no_note_and_sends_none():
    card = _card(_body("claude_trust_folder"), "friendly")
    assert card["no"]["note_required"] is False
    [press] = D.acts(card, "no")
    assert press["json"]["keys"] == ["2"]
    assert (
        card["no"]["effect"]
        == "The agent quits. The session and its work stay. Answers “2. No, exit”"
    )


#: The same prompts, as ``GET /dialog`` serves them, for the desktop's own
#: card builder (frontend/src/__tests__/cardWordsMatch.test.ts runs the same
#: rules over lib/decisions + lib/cardFace). Rewrite it with
#: ``MF_WRITE_PROMPTS=1 uv run pytest tests/unit/test_card_words_match.py``.
DESKTOP_COPY = (
    Path(__file__).resolve().parents[2]
    / "frontend"
    / "src"
    / "__tests__"
    / "fixtures"
    / "recordedPrompts.json"
)


def _desktop_copy() -> str:
    import json

    out = {}
    for name in SCREENS:
        body = _body(name)
        if body.get("parsed"):
            out[name] = dict(body, kind=body.get("kind") or "dialog")
    return json.dumps(out, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def test_the_desktop_copy_of_the_recorded_prompts_is_current():
    import os

    want = _desktop_copy()
    if os.environ.get("MF_WRITE_PROMPTS") == "1":
        DESKTOP_COPY.parent.mkdir(parents=True, exist_ok=True)
        DESKTOP_COPY.write_text(want, encoding="utf-8")
    assert (
        DESKTOP_COPY.read_text(encoding="utf-8") == want
    ), "run MF_WRITE_PROMPTS=1 uv run pytest tests/unit/test_card_words_match.py"
