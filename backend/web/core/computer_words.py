"""Which computer the words say: "on ml-rig", "ml-rig: …", "on the mac mini".

The top box (core.prompt_router ``split``) asks :func:`find` for each piece:
the words that only say where (``on the mac mini``, ``in a new session on
my laptop``, ``start something on ml-rig to``) are taken out, and the
computer they name is where the piece goes. Pure: the computers come in
as plain dicts (:func:`computers` builds them from ``GET /api/devices``'s
list, the fleet's roster and this computer's own names). docs/web-ui.md
"Sending to a session" → "On another computer".

A computer is called by its key (its tailnet name), its host name or how
it is labelled, with dashes, spaces or nothing between the words, and
without its number part ("ml rig" for ml-rig-2023-1), or by its first or
last words ("the mini" for "Sam's Mac mini"), when only that computer
fits. Two fit: :func:`find` names both and the caller asks which. "on"
with something that is no computer stays plain text ("on main", "on
Monday", "deploy on the server").
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List, Optional, Sequence, Tuple

#: One word alone that never names a computer, however one is called:
#: the words people put after "on" that mean something else.
GENERIC = frozenset("""
    a an the this that it its my our your their his her here there
    main master trunk head dev develop development prod production staging stage
    test tests testing qa server servers client clients host local remote cloud
    web site page pages app apps api apis ui ux screen tab panel menu settings
    branch branches repo repos project projects code file files folder line lines
    top bottom left right side front back end start mobile phone desktop laptop
    computer machine box device rig mac pc windows linux ubuntu wsl
    monday tuesday wednesday thursday friday saturday sunday today tomorrow
    tonight morning afternoon evening night weekend week weekends time
    hold call board fire track it schedule demand top average purpose
    new old one two all every each both other same first last next
    github gitlab slack jira email docs doc readme ci cd pr prs
    """.split())

#: One word that is never a computer even when it is one's whole name: a
#: computer called "laptop" is "on my laptop", one called "main" is not.
NEVER = frozenset("""
    a an the this that it its my our your their here there main master trunk
    head monday tuesday wednesday thursday friday saturday sunday today
    tomorrow tonight morning afternoon evening night weekend time hold call
    board fire track schedule demand top average purpose
    """.split())

#: Words a whole computer name may still be when it is just this one word
#: and said with "computer" / "machine" after it ("on the server machine").
_KIND_AFTER = r"(?:\s+(?:computer|machine|box|laptop|desktop|mac|pc))?"

#: Verbs after which "on <name>" is the work's subject, not a place
#: ("work on acme-api" when acme-api is also a project here).
_SUBJECT_VERB_RE = re.compile(
    r"(?:work|works|working|worked|focus|focusing|focused|look|looking|"
    r"keep|keeping|carry|carrying|go|going|move|moving|build|building|"
    r"comment|commenting|report|reporting)\s*$",
    re.I,
)

#: What may follow one word of a computer's name for it to be the place.
_PLACE_ENDS_RE = re.compile(
    r"\s*(?:$|[,.;:!?)\u2014\u2013]|(?:and|to|that|which|please|now|too|"
    r"first|instead|then|so|for|tonight|today|tomorrow|later)\b)",
    re.I,
)

_QUOTES = str.maketrans({c: "'" for c in "‘’‚‛′ʼ＇`´"})


def _fold(name: str) -> str:
    return unicodedata.normalize("NFKC", str(name or "")).translate(_QUOTES).casefold()


def key_of(name: str) -> str:
    """How a name compares (as core.remote ``name_key``): letters and digits
    only, case folded — ``ML-Rig 2023`` is ``mlrig2023``."""
    return "".join(ch for ch in _fold(name) if ch.isalnum())


def _tokens(name: str) -> List[str]:
    return re.findall(r"[^\W_]+", _fold(name))


def forms(name: str) -> List[Tuple[str, ...]]:
    """The ways ``name`` may be said, as word tuples, longest first: the
    whole name; without its number part (``ml-rig-2023-1`` → ``ml rig``);
    without an owner's name (``Sam's Mac mini`` → ``mac mini``); and its
    first or last words, none of them one word that names anything else
    (:data:`GENERIC`), a number or under three letters."""
    toks = _tokens(name)
    if not toks:
        return []
    out: List[Tuple[str, ...]] = []

    def add(t: Sequence[str], whole: bool = False) -> None:
        t = tuple(t)
        if not t or t in out:
            return
        if len(t) == 1 and (len(t[0]) < 3 or t[0].isdigit()):
            return
        if len(t) == 1 and t[0] in (NEVER if whole else GENERIC):
            return
        if all(w.isdigit() for w in t):
            return
        out.append(t)

    add(toks, whole=True)
    bases = [toks]
    # An owner's name: "sam's mac mini" → ("sam", "s", "mac", "mini").
    if len(toks) >= 3 and toks[1] == "s":
        bases.append(toks[2:])
    for base in list(bases):
        bare = list(base)
        while bare and bare[-1].isdigit():
            bare.pop()
        if bare and bare != base:
            bases.append(bare)
    for base in bases:
        add(base)
        for n in range(len(base) - 1, 0, -1):
            add(base[:n])
            add(base[-n:])
    return sorted(out, key=lambda t: (-len(t), -sum(len(w) for w in t)))


def _form_re(form: Sequence[str]) -> str:
    return r"[\s\-_.']*".join(re.escape(w) for w in form)


def computers(
    devices: Iterable[dict],
    roster: Optional[dict] = None,
    me: Optional[dict] = None,
) -> List[dict]:
    """The computers a person may name, as :func:`find` takes them::

        {"key", "label", "names": [...], "online": bool, "here": bool,
         "heard": epoch s | 0}

    ``devices``: ``GET /api/devices``'s ``devices`` (``device``, ``host``,
    ``connected``); ``roster``: the fleet's live members by key (``host``,
    ``dns``), listed even while off; ``me``: this computer (``key``,
    ``host``, ``dns``), ``here: true``."""
    out: dict = {}
    for d in devices or []:
        if not isinstance(d, dict):
            continue
        key = str(d.get("device") or d.get("key") or "").strip()
        if not key:
            continue
        host = str(d.get("host") or "").strip()
        names = [n for n in (key, host, str(d.get("dns") or "").split(".")[0]) if n]
        out[key] = {
            "key": key,
            "label": host or key,
            "names": list(dict.fromkeys(names)),
            "online": bool(d.get("connected")),
            "here": False,
            "heard": float(d.get("heard") or 0.0),
        }
    for key, m in (roster or {}).items():
        if not key or not isinstance(m, dict):
            continue
        host = str(m.get("host") or "").strip()
        dns = str(m.get("dns") or "").split(".")[0]
        entry = out.setdefault(
            key,
            {
                "key": key,
                "label": host or key,
                "names": [],
                "online": False,
                "here": False,
                "heard": 0.0,
            },
        )
        for n in (key, host, dns):
            if n and n not in entry["names"]:
                entry["names"].append(n)
    if me and str(me.get("key") or ""):
        key = str(me["key"])
        out.pop(key, None)
        host = str(me.get("host") or "")
        dns = str(me.get("dns") or "").split(".")[0]
        out[key] = {
            "key": key,
            "label": host or key,
            "names": list(dict.fromkeys(n for n in (key, host, dns) if n)),
            "online": True,
            "here": True,
            "heard": 0.0,
        }
    return list(out.values())


def _computer_forms(comps: List[dict]) -> List[Tuple[Tuple[str, ...], dict]]:
    """Every form of every computer's names → the computers it fits."""
    pairs = []
    for c in comps:
        seen = set()
        for n in c.get("names") or []:
            for f in forms(n):
                if f not in seen:
                    seen.add(f)
                    pairs.append((f, c))
    return pairs


#: "in a new session", "as a new agent", "in a fresh session" before "on".
_NEW_SESSION = (
    r"(?:(?:in|as|with|into|start|open|make|create|spin\s+up|kick\s+off|launch)\s+)?"
    r"(?:a\s+)?(?:new|fresh|separate|another)\s+(?:session|agent|one|window)\s+"
)
#: After the computer: words that keep pointing at it ("on ml-rig, please").
_TIDY_LEAD_RE = re.compile(
    r"^\s*(?:(?:please|pls|can\s+you|could\s+you)\s+)?"
    r"(?:(?:start|open|spin\s+up|launch|kick\s+off|run|make|create|do|put)\s+)?"
    r"(?:(?:a\s+)?(?:new\s+|fresh\s+)?(?:session|agent)|something|this|that|it|one)?"
    r"\s*(?:(?:to|that|which|and|for|so\s+it|who)\s*[:,]?\s+|[:,\u2014\u2013-]+\s*)",
    re.I,
)


def _tidy(text: str) -> str:
    t = re.sub(r"\s+([,.;:!?])", r"\1", text)
    t = re.sub(r"([,;:])(?=[,.;:!?])", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"^[,;:\u2014\u2013-]+\s*", "", t)
    t = re.sub(r"\s*[,;:\u2014\u2013-]+$", "", t)
    return t.strip()


def _lead_tidy(text: str) -> str:
    """Words left at the start that only pointed at the computer ("start
    something to", "a new session that", "run this:") → gone."""
    m = _TIDY_LEAD_RE.match(text)
    if m and m.end() < len(text) and text[m.end() :].strip():
        return text[m.end() :].strip()
    return text


def find(
    text: str,
    comps: List[dict],
    taken: Iterable[str] = (),
) -> Optional[dict]:
    """Where ``text`` says it goes, among ``comps`` (:func:`computers`)::

        {"text": the words left, "said": the words that said where,
         "computers": [one, or every one that fits]}

    or None when no computer is said. ``taken``: the names of sessions and
    projects HERE; a lead ``<name>:`` that is one of them is that session,
    not a computer, and so is ``work on <name>``."""
    t = str(text or "")
    if not t.strip() or not comps:
        return None
    pairs = _computer_forms(comps)
    if not pairs:
        return None
    taken_keys = {key_of(n) for n in taken or () if key_of(n)}
    alts = sorted({f for f, _c in pairs}, key=lambda f: (-len(f), -len("".join(f))))
    names_re = "|".join(_form_re(f) for f in alts)
    found = []
    # "ml-rig: fix the …" / "@ml-rig fix …": the computer first.
    lead = re.match(
        r"^\s*(?:@(?P<at>%s)(?![\w-])\s+|(?P<name>%s)(?![\w-])\s*"
        r"(?:[:>\u2014\u2013]|-\s)\s*)" % (names_re, names_re),
        t,
        re.I,
    )
    said = lead and (lead.group("at") or lead.group("name"))
    if said and key_of(said) not in taken_keys:
        found.append((lead.start(), lead.end(), said))
    # "use the rig to export …", "use my laptop for …": the computer, then
    # the work.
    use = re.match(
        r"^\s*(?:please\s+)?use\s+(?:the\s+|my\s+|our\s+)?(?P<name>%s)(?![\w-])"
        r"\s+(?:to|for)\s+" % names_re,
        t,
        re.I,
    )
    if use and not found and key_of(use.group("name")) not in taken_keys:
        found.append((use.start(), use.end(), use.group("name")))
    # "… on (the|my) <name> (computer)", "in a new session on <name>".
    on_re = re.compile(
        r"(?P<pre>(?:%s)?(?:over\s+|right\s+)?)\bon\s+(?:the\s+|my\s+|our\s+)?"
        r"(?P<name>%s)(?![\w-])(?!['\u2019]s\b)(?P<kind>%s)"
        % (_NEW_SESSION, names_re, _KIND_AFTER),
        re.I,
    )
    wholes = {tuple(_tokens(n)) for c in comps for n in c.get("names") or []}
    for m in on_re.finditer(t):
        name = m.group("name")
        before = t[: m.start()]
        if key_of(name) in taken_keys and _SUBJECT_VERB_RE.search(before):
            continue  # "work on acme-api": the project, not a computer
        toks = tuple(_tokens(name))
        if len(toks) == 1 and toks not in wholes and not m.group("kind").strip():
            # One word of a longer name ("the mini" for Sam's Mac mini) is
            # the computer only where the place ends: "on the mini map" is
            # a map.
            if not _PLACE_ENDS_RE.match(t[m.end() :]):
                continue
        found.append((m.start(), m.end(), name))
    if not found:
        return None
    # The first said wins; every computer its words fit is listed.
    start, end, name = found[0]
    want = tuple(_tokens(name))
    fits = []
    for f, c in pairs:
        if f == want and c not in fits:
            fits.append(c)
    if not fits:
        k = key_of(name)
        fits = [c for f, c in pairs if "".join(f) == k]
        fits = [c for i, c in enumerate(fits) if c not in fits[:i]]
    if len(fits) > 1:
        # One computer's whole name beats another's partial form: "mac-mini"
        # is the computer called mac-mini, not also "sams-mac-mini".
        whole = [
            c
            for c in fits
            if any(tuple(_tokens(n)) == want for n in c.get("names") or [])
        ]
        if len(whole) == 1:
            fits = whole
    if not fits:
        return None
    left = t[:start] + (" " if start and end < len(t) else "") + t[end:]
    rest = _tidy(left)
    if (
        start == 0
        or not _tidy(t[:start])
        or re.fullmatch(r"\s*(?:please|pls|ok(?:ay)?|hey|so)?[\s,]*", t[:start], re.I)
    ):
        rest = _lead_tidy(rest)
    elif re.match(
        r"^\s*(?:please\s+)?(?:start|open|spin\s+up|launch|kick\s+off|run)\b",
        rest,
        re.I,
    ):
        rest = _lead_tidy(rest)
    return {"text": rest, "said": t[start:end].strip(), "computers": fits}


def label(c: Optional[dict]) -> str:
    """How a computer is named to a person: its label, else its key."""
    if not c:
        return ""
    return str(c.get("label") or c.get("key") or "")


def which_words(fits: List[dict]) -> str:
    """The question when the words fit two computers or more."""
    names = [label(c) for c in fits]
    if len(names) == 2:
        return "Which computer: %s or %s?" % tuple(names)
    return "Which computer: %s or %s?" % (", ".join(names[:-1]), names[-1])
