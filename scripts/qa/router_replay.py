"""Router replay: the router measured on this computer's own use.

    python scripts/qa/router_replay.py [--days 60] [--scorer today|fits|both]
    python scripts/qa/router_replay.py --days 90 --part tune   # tune on these
    python scripts/qa/router_replay.py --days 90 --part test   # report these
    python scripts/qa/router_replay.py --public [--set dev]    # invented set

``--part`` splits the prompts in time: ``test`` is the last ``--cut-days``
(30), kept apart while tuning; ``tune`` the ones before. Every prompt still
builds what the router knows; only the scoring is split. (Wave 1.36: one
choice, that every word fades with age, was made after seeing ``test``.)

It reads this computer's Claude transcripts (``~/.claude/projects/*/*.jsonl``,
the files the app already reads) READ-ONLY, finds each prompt a person typed,
in time order, and asks the router where it goes with only what was known
before it: the sessions open or used in the last 14 days and what each had
done until then. The truth is the session it was typed into.

PRIVATE: nothing read here leaves this process. No prompt, name or path is
printed, logged, written to a file or sent anywhere; the report is counts
and scores only, and the disagreements are listed by number. ``--show N``
prints prompt N and the two sessions for a hand count, and only to a person
at a terminal (stdin and stdout both a TTY); it refuses otherwise, so an
agent that runs this never sees the text.

What counts as a person's prompt: a user turn the CLI marks typed by a human,
minus agent briefs (a worker's first prompt), MindFlock messages, hooks and
notices, slash commands, pasted blocks, long pastes, and the texts MindFlock
types itself (the same long text in three or more sessions).

Each prompt is one of three kinds: a follow-up in the session the person
typed in last, back to a session from earlier, or a new thing (the first
prompt of a new session). Each answer is one of: right first (the first
place is the truth, sent or offered first), right in the top 3 (among the
first three sessions it offers), asked (held for the person), WRONG (sent to
another session without asking), a new session started though the truth was
an open one. ``in-ask``: of the prompts it asked about, how often the right
place was among the ones offered.

Two ways in: the top box (``split`` with ``here`` = the session in focus,
taken to be the one the person typed in last, as Dispatch does) and a
tile's quiet hint (``elsewhere`` with that ``here``).
"""

from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

os.environ.setdefault("MINDFLOCK_ROUTER_FILE", os.devnull)

from backend.task_headline import task_headline  # noqa: E402
from backend.web.core import prompt_router as pr  # noqa: E402

try:  # the scorer's records (absent on a tree from before them)
    from backend.web.core import session_topics as topics  # noqa: E402
except ImportError:  # pragma: no cover
    topics = None

OPEN_HOURS = 48  # used in the last 48 h: open; older (to 14 days): closed
KEEP_DAYS = 14
FLEET_MAX = 40
TEMPLATE_SESSIONS = 3  # the same long text in this many sessions: MindFlock's
TEMPLATE_CHARS = 40
LONG_CHARS = 1500
PERSON_SOURCES = {"typed", "queued", "suggestion_accepted"}
_WT_RE = re.compile(
    r"[\\/]\.mindflock[\\/]worktrees[\\/][^\\/]+[\\/](?P<t>[^\\/]+?)_[0-9a-f]{8,}$"
)
_FILE_TOOLS = {
    "Read": "read",
    "Edit": "edit",
    "MultiEdit": "edit",
    "Write": "edit",
    "NotebookEdit": "edit",
}


def _ts(raw) -> float:
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _text_of(d: dict) -> Optional[str]:
    c = (d.get("message") or {}).get("content")
    if isinstance(c, list):
        parts = [
            b.get("text", "")
            for b in c
            if isinstance(b, dict) and b.get("type") == "text"
        ]
        if not parts or any(
            isinstance(b, dict) and b.get("type") == "tool_result" for b in c
        ):
            return None
        c = "\n".join(parts)
    return c if isinstance(c, str) else None


def _machine(s: str, d: dict) -> str:
    """Why a typed turn is not the person's own words, or ""."""
    t = s.lstrip()
    if d.get("isMeta") or d.get("isCompactSummary"):
        return "meta"
    if t.startswith(
        ("<command-name>", "<command-message>", "/", "<local-command", "Caveat:")
    ):
        return "slash"
    if "MindFlock message" in t[:200]:
        return "message"
    if (
        "You are MindFlock worker session" in t
        or "MindFlock fence" in t[:300]
        or "report_result" in t
        or "/briefs/" in t
    ):
        return "brief"
    if t.startswith("<"):
        return "notice"
    if "<pasted_content" in t or t.startswith("[Pasted text") or "[Pasted text" in t:
        return "paste"
    if t.startswith("This session is being continued"):
        return "meta"
    if len(t) > LONG_CHARS:
        return "long"
    return ""


def session_key(cwd: str) -> str:
    return (cwd or "").rstrip("/\\")


def title_of(key: str) -> str:
    m = _WT_RE.search(key)
    if m:
        return m.group("t")
    return re.split(r"[\\/]", key)[-1] or "home"


# --------------------------------------------------------------------------- #
# Reading: one timeline of events, every session's
# --------------------------------------------------------------------------- #
def read_events(root: str, since: float, until: float):
    """``(events, stats)``: events ``(ts, order, key, kind, value)`` in time
    order. Kinds: ``person`` (text), ``task`` (a machine first prompt),
    ``title`` (the CLI's own title), ``branch``, ``reply`` (assistant text),
    ``file`` ((op, path)), ``pr`` ((number, url)), ``line``."""
    stats = collections.Counter()
    events = []
    seen = set()
    order = 0
    texts_by_key: Dict[str, set] = collections.defaultdict(set)
    person_raw = []
    for f in sorted(glob.glob(os.path.join(root, "*", "*.jsonl"))):
        stats["files"] += 1
        key = None
        last_ts = 0.0
        first_prompt = True
        try:
            fh = open(f, errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict):
                    continue
                typ = d.get("type")
                ts = _ts(d.get("timestamp")) or last_ts
                if d.get("cwd") and key is None:
                    key = session_key(d["cwd"])
                if key is None:
                    continue
                last_ts = ts or last_ts
                if not ts or ts < since - KEEP_DAYS * 86400 or ts > until:
                    continue
                order += 1
                if typ in ("ai-title", "custom-title"):
                    v = d.get("aiTitle") or d.get("customTitle")
                    if v:
                        events.append((ts, order, key, "title", str(v)))
                    continue
                if typ == "pr-link":
                    events.append(
                        (
                            ts,
                            order,
                            key,
                            "pr",
                            (d.get("prNumber"), d.get("prUrl") or ""),
                        )
                    )
                    continue
                if typ == "user":
                    if d.get("gitBranch"):
                        events.append((ts, order, key, "branch", d["gitBranch"]))
                    s = _text_of(d)
                    if s is None:
                        events.append((ts, order, key, "line", None))
                        continue
                    uid = d.get("uuid") or ""
                    if uid and uid in seen:
                        continue
                    seen.add(uid)
                    o = d.get("origin")
                    human = (
                        d.get("promptSource") in PERSON_SOURCES
                        and isinstance(o, dict)
                        and o.get("kind") == "human"
                    )
                    why = _machine(s, d) if human else "not typed"
                    if not why and first_prompt and d.get("entrypoint") == "sdk-cli":
                        why = "helper"
                    if why:
                        stats["dropped:" + why] += 1
                        if first_prompt and why in ("brief", "long", "paste"):
                            events.append((ts, order, key, "task", s[:400]))
                            first_prompt = False
                        continue
                    first_prompt = False
                    norm = " ".join(s.lower().split())
                    texts_by_key[norm].add(key)
                    person_raw.append((ts, order, key, s, norm))
                    continue
                if typ == "assistant":
                    for b in (d.get("message") or {}).get("content") or []:
                        if not isinstance(b, dict):
                            continue
                        if b.get("type") == "text" and b.get("text"):
                            events.append((ts, order, key, "reply", b["text"][-2000:]))
                        elif (
                            b.get("type") == "tool_use" and b.get("name") in _FILE_TOOLS
                        ):
                            p = (b.get("input") or {}).get("file_path") or (
                                b.get("input") or {}
                            ).get("notebook_path")
                            if p:
                                events.append(
                                    (
                                        ts,
                                        order,
                                        key,
                                        "file",
                                        (_FILE_TOOLS[b["name"]], str(p)),
                                    )
                                )
                    events.append((ts, order, key, "line", None))
    for ts, o, key, s, norm in person_raw:
        if len(norm) >= TEMPLATE_CHARS and len(texts_by_key[norm]) >= TEMPLATE_SESSIONS:
            stats["dropped:mindflock's own"] += 1
            continue
        if ts < since:
            events.append((ts, o, key, "past", s))
            continue
        events.append((ts, o, key, "person", s))
    events.sort(key=lambda e: (e[0], e[1]))
    return events, stats


class _Seen:
    """What the server knew of one session at a moment."""

    def __init__(self, key: str, ts: float):
        self.key = key
        self.title = title_of(key)
        self.first = ts
        self.last = ts
        self.task = ""
        self.headline = ""
        self.cli_title = ""
        self.branch = ""
        self.reply = ""
        self.pr = None
        self.prompts: List[tuple] = []
        self.files: List[tuple] = []
        self.started = False
        self.parent = ""
        self.topics = topics.blank() if topics else {}
        self.said_new = None

    def row(self, now: float) -> dict:
        r = {
            "title": self.title,
            "path": self.key,
            "branch": self.branch,
            "task_headline": self.headline or task_headline(self.task) or "",
            "last_turn": self.reply,
            "activity": "idle",
            "activity_since": self.last,
        }
        if self.parent:
            r["parent"] = self.parent
        if now - self.last > OPEN_HOURS * 3600:
            r["activity"] = "closed"
            r["closed"] = {"id": self.title, "at": self.last}
        return r


def replay(events, scorers, tiles=None, limit: int = 0):
    """Walk the timeline; at each person prompt ask every scorer. Yields
    ``(n, kind, truth_title, {scorer: answer}, fleet_size)``."""
    tiles = tiles or {}
    seen: Dict[str, _Seen] = {}
    last_key = None
    n = 0
    for ts, _o, key, kind, value in events:
        s = seen.get(key)
        if kind in ("person", "past"):
            fleet = [
                x
                for x in seen.values()
                if x.started and x.key != "" and ts - x.last <= KEEP_DAYS * 86400
            ]
            fleet.sort(key=lambda x: -x.last)
            fleet = fleet[:FLEET_MAX]
            if kind == "person" and fleet:
                if s is None or not s.started:
                    k = "new"
                elif key == last_key:
                    k = "follow"
                else:
                    k = "back"
                n += 1
                truth = title_of(key) if k != "new" else ""
                titles = [x.title for x in fleet]
                if k != "new" and truth not in titles:
                    k = "new"  # gone from the fleet: a new session in effect
                    truth = ""
                here = (
                    title_of(last_key)
                    if last_key and title_of(last_key) in titles
                    else ""
                )
                for x in fleet:
                    # What it said last, read as the server does when a turn ends.
                    if topics and x.said_new:
                        topics.note_said(x.topics, x.said_new[1], x.said_new[0])
                        x.said_new = None
                rows = [x.row(ts) for x in fleet]
                ans = {
                    name: fn(value, rows, here, ts, fleet)
                    for name, fn in scorers.items()
                }
                tile = {}
                if truth:
                    for name, fn in tiles.items():
                        # typed in the right tile: a hint is a false alarm;
                        # back to an earlier one, typed in the last: a catch
                        tile[name] = (
                            fn(value, truth, rows, ts, fleet),
                            (
                                fn(value, here, rows, ts, fleet)
                                if here and here != truth
                                else None
                            ),
                        )
                yield n, k, truth, ans, len(rows), value, key, tile, ts
                if limit and n >= limit:
                    return
            if s is None:
                s = seen[key] = _Seen(key, ts)
            s.started = True
            s.prompts.append((ts, value))
            s.prompts = s.prompts[-40:]
            topics and topics.note_prompt(s.topics, value, ts)
            h = task_headline(value)
            if h:
                s.headline = h
            s.last = ts
            last_key = key
            continue
        if s is None:
            s = seen[key] = _Seen(key, ts)
        if kind in ("line", "reply", "file", "task"):
            # Only what the session did: a branch read off the person's own
            # prompt line must not make it look active before that prompt.
            s.last = max(s.last, ts)
        if kind == "task":
            s.task = value
            s.started = True
            m = re.search(r'spawned by "([^"]+)"', value)
            if m:
                s.parent = m.group(1)
        elif kind == "title":
            s.cli_title = value
        elif kind == "branch":
            s.branch = value
        elif kind == "reply":
            s.reply = " ".join(value.split())[-pr.REPLY_TAIL_CHARS :]
            s.said_new = (ts, value)
        elif kind == "file":
            op, path = value
            rel = path[len(s.key) + 1 :] if path.startswith(s.key + os.sep) else path
            topics and topics.note_file(s.topics, op, rel, ts)
        elif kind == "pr":
            s.pr = value
            topics and topics.note_pr(s.topics, value[0])


# --------------------------------------------------------------------------- #
# Scorers: each answers {"places": [title | "" (new) | "?" (other)], "sent": bool}
# --------------------------------------------------------------------------- #
def _place_name(p: Optional[dict]) -> str:
    if not p:
        return "?"
    if p.get("kind") == "session":
        return str(p.get("title") or "?")
    if p.get("kind") == "new":
        return ""
    return "?"


def today_topbox(
    text: str, rows: List[dict], here: str, now: float, fleet=None
) -> dict:
    """The top box as Dispatch runs it, words only (the model off)."""
    from backend.web.core import work_place

    at = work_place.project_of(here, rows) if here else None
    pieces = pr.split(
        text, rows, settings={"model": "words"}, guess=(lambda _t: at) if at else None
    )
    if at:
        pieces = pr.hold_unclear(pieces, rows, at)
    return _from_pieces(pieces)


def _from_pieces(pieces: List[dict]) -> dict:
    if not pieces:
        return {"places": [], "sent": False, "wrong_any": []}
    sent_to = [_place_name(p.get("to")) for p in pieces if p.get("to")]
    first = pieces[0]
    if first.get("to"):
        places = [_place_name(first["to"])]
        sent = True
    else:
        places = [_place_name(c) for c in first.get("choices") or []]
        sent = False
    return {"places": places, "sent": sent, "sent_to": sent_to}


def today_tile(text: str, here: str, rows: List[dict], now: float, fleet=None) -> str:
    """A tile's quiet hint today: the title ``elsewhere`` names, or ""."""
    hint = pr.elsewhere(text, here, rows)
    return hint["title"] if hint else ""


def fits_topbox(text: str, rows: List[dict], here: str, now: float, fleet=None) -> dict:
    """The top box with the scorer: rows carry their records, ``here`` the
    session in focus."""
    rows = _with_topics(rows, fleet)
    with topics.context(here=here, now=now, signals_={}):
        return today_topbox(text, rows, here, now)


def fits_tile(text: str, here: str, rows: List[dict], now: float, fleet=None) -> str:
    rows = _with_topics(rows, fleet)
    with topics.context(here=here, now=now, signals_={}):
        got = topics.fits(text, rows, here=here, want="tile", now=now)
    return got["fits"][0]["title"] if got["fits"] else ""


def _with_topics(rows: List[dict], fleet) -> List[dict]:
    if not fleet:
        return rows
    by = {x.title if hasattr(x, "title") else x["name"]: x for x in fleet}
    out = []
    for r in rows:
        x = by.get(r["title"]) or by.get(str(r["title"]).split("::")[-1])
        rec = getattr(x, "topics", None) if x is not None else None
        if rec is None and isinstance(x, dict):
            rec = x.get("topics")
        out.append(dict(r, topics=rec) if rec else r)
    return out


#: How many prompts the ``started`` scorer met a moment after a start.
JUST_STARTED: collections.Counter = collections.Counter()


def _just_started(here: str, now: float, fleet) -> Optional[tuple]:
    """``(at, text)`` of ``here``'s first prompt when the person typed it
    there a moment ago, as its first task with nothing since (the case
    prompt_router._focus_piece asks in, ``sent_started``); None otherwise."""
    # The --public set's fleet is plain dicts (as :func:`_with_topics`
    # reads it): no prompts of its own, so never "just started".
    x = next((x for x in fleet or [] if getattr(x, "title", None) == here), None)
    if x is None or x.task or len(x.prompts) != 1:
        return None
    at, text = x.prompts[0]
    if now - at > pr.STARTED_ASK_S:
        return None
    return at, text


def started_topbox(
    text: str, rows: List[dict], here: str, now: float, fleet=None, rule=True
) -> dict:
    """The top box a moment after the person's first prompt started
    ``here``: focus by that send (``sent_at``), as Dispatch has it. Any
    other prompt: as ``fits``. ``rule=False``: the same focus without the
    ask (``--diff started_before,started``)."""
    first = _just_started(here, now, fleet) if here else None
    if first is None:
        return fits_topbox(text, rows, here, now, fleet)
    if rule:
        JUST_STARTED["prompts"] += 1
    rows = _with_topics(rows, fleet)
    gate = []
    keep = pr.new_after_send_why

    def why(t, mine):
        gate.append(keep(t, mine) or "asked")
        return gate[-1] if gate[-1] != "asked" else ""

    pr.new_after_send_why = why
    try:
        with topics.context(
            here=here,
            now=now,
            signals_={},
            sent_at=first[0],
            sent_text=first[1],
            sent_started=rule,
        ):
            ans = today_topbox(text, rows, here, now)
    finally:
        pr.new_after_send_why = keep
    ans["just_started"] = True
    ans["just_gate"] = gate[0] if gate else "not reached"
    if ans.get("sent"):
        ans["just_to"] = "it" if here in (ans.get("sent_to") or []) else "elsewhere"
    return ans


def started_before_topbox(
    text: str, rows: List[dict], here: str, now: float, fleet=None
) -> dict:
    """``started`` without the ask (it was sent to ``here``, as before)."""
    return started_topbox(text, rows, here, now, fleet, rule=False)


SCORERS = {"today": today_topbox}
TILES = {"today": today_tile}
if topics is not None:
    SCORERS["fits"] = fits_topbox
    TILES["fits"] = fits_tile
    SCORERS["started"] = started_topbox
    SCORERS["started_before"] = started_before_topbox


def grade(truth: str, ans: dict) -> str:
    """One of right, top3, asked, wrong, needless_new, other."""
    places = ans.get("places") or []
    sent_to = ans.get("sent_to") or []
    for t in sent_to:
        if t not in ("", "?") and t != truth:
            return "wrong"
    if ans.get("sent"):
        if places and places[0] == truth:
            return "right"
        if places and places[0] == "" and truth:
            return "needless_new"
        if places and places[0] not in ("", "?") and truth == "":
            return "wrong"
        return "other"
    if places and places[0] == truth:
        return "right_asked"
    # top3: among the first three sessions it offers (a new session offered
    # first does not push one out); for new work, new among the first three.
    sessions = [t for t in places if t not in ("", "?")]
    if (truth in sessions[:3]) if truth else ("" in places[:3]):
        return "top3"
    if truth in places:
        return "in_q"
    return "asked"


COLS = [
    "right",
    "right_asked",
    "top3",
    "in_q",
    "asked",
    "wrong",
    "needless_new",
    "other",
]


def table(rows_by_kind: Dict[str, collections.Counter]) -> str:
    out = [
        "%-8s %5s %6s %6s %6s %6s %6s %6s %6s | %6s %6s %7s"
        % (
            "kind",
            "n",
            "sent✓",
            "first?",
            "top3",
            "asked",
            "WRONG",
            "new!",
            "other",
            "first",
            "top3",
            "in-ask",
        )
    ]
    total = collections.Counter()
    for k in ("follow", "back", "new"):
        c = rows_by_kind.get(k, collections.Counter())
        total.update(c)
        out.append(_line(k, c))
    out.append(_line("all", total))
    return "\n".join(out)


def _line(k: str, c: collections.Counter) -> str:
    n = sum(c.values()) or 1
    first = c["right"] + c["right_asked"]
    held = c["right_asked"] + c["top3"] + c["in_q"] + c["asked"]
    # in-ask: of the prompts it asked about, the right place was among the
    # ones offered (at most three sessions and "new session").
    return "%-8s %5d %6d %6d %6d %6d %6d %6d %6d | %5.0f%% %5.0f%% %6.0f%%" % (
        k,
        sum(c.values()),
        c["right"],
        c["right_asked"],
        c["top3"],
        c["asked"] + c["in_q"],
        c["wrong"],
        c["needless_new"],
        c["other"],
        100.0 * first / n,
        100.0 * (first + c["top3"]) / n,
        100.0 * (c["right_asked"] + c["top3"] + c["in_q"]) / (held or 1),
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument(
        "--days", type=float, default=60.0, help="prompts of the last N days"
    )
    ap.add_argument(
        "--until", default="", help="ISO time: replay up to here (default now)"
    )
    ap.add_argument("--scorer", default="all")
    ap.add_argument(
        "--diff",
        default="",
        help="a,b: count the prompts whose answer changed from scorer a to b,"
        " by kind and by grade (counts only)",
    )
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument(
        "--show", type=int, default=0, help="prompt N, for a person at a terminal"
    )
    ap.add_argument("--public", action="store_true", help="the invented set only")
    ap.add_argument(
        "--set", default="", help="with --public: held_out, dev or unseen only"
    )
    ap.add_argument(
        "--part",
        default="all",
        choices=("all", "tune", "test"),
        help="tune: prompts before the cut; test: the last --cut-days, kept apart",
    )
    ap.add_argument(
        "--cut-days",
        type=float,
        default=30.0,
        help="the test part: prompts of the last N days (default 30)",
    )
    args = ap.parse_args(argv)
    if args.show and not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("--show prints a prompt: only for a person at a terminal.")
        return 2
    scorers = dict(SCORERS)
    try:
        from scripts.qa import router_replay_fits  # noqa: F401  (added with the scorer)
    except ImportError:
        pass
    if args.scorer != "all":
        scorers = {k: v for k, v in scorers.items() if k in args.scorer.split(",")}
    if args.public:
        return public(
            scorers, (args.set,) if args.set else ("held_out", "dev", "unseen")
        )
    until = _ts(args.until) if args.until else time.time()
    since = until - args.days * 86400
    started = time.time()
    events, stats = read_events(args.root, since, until)
    by = {name: collections.defaultdict(collections.Counter) for name in scorers}
    disagree = collections.defaultdict(list)
    fleet_sizes = []
    tiles = {k: v for k, v in TILES.items() if k in scorers}
    tilec = {name: collections.Counter() for name in tiles}
    cut = until - args.cut_days * 86400
    diff = tuple(x for x in args.diff.split(",") if x) if args.diff else ()
    changed = collections.Counter()
    for n, k, truth, ans, size, text, key, tile, ts in replay(
        events, scorers, tiles, args.limit
    ):
        if (args.part == "tune" and ts >= cut) or (args.part == "test" and ts < cut):
            continue  # history still builds from every prompt; only scoring is split
        for name, (alarm, catch) in tile.items():
            tilec[name]["typed right"] += 1
            tilec[name]["false hint"] += bool(alarm)
            if catch is not None:
                tilec[name]["typed in the last tile, meant another"] += 1
                tilec[name]["caught"] += catch == truth
                tilec[name]["wrong hint"] += bool(catch) and catch != truth
        fleet_sizes.append(size)
        if args.show and n == args.show:
            print("prompt %d (%s): %s" % (n, k, text))
            print("typed in:", truth or "(a new session)")
            for name, a in ans.items():
                print("%s: %s" % (name, a))
            return 0
        grades = {}
        for name, a in ans.items():
            g = grade(truth, a)
            grades[name] = g
            by[name][k][g] += 1
            if g in ("wrong",) or (a.get("sent") and g == "needless_new"):
                disagree[name].append(n)
        if ans.get("started", {}).get("just_started"):
            g = grades.get("started")
            to = ans["started"].get("just_to")
            gate = ans["started"].get("just_gate")
            JUST_STARTED[
                (k, g + (" (sent to %s)" % to if to else "") + ", rule: " + gate)
            ] += 1
        if diff and all(d in ans for d in diff):
            was, now_ = (ans[d] for d in diff)
            if (was.get("places"), was.get("sent")) != (
                now_.get("places"),
                now_.get("sent"),
            ):
                changed[(k, grades[diff[0]], grades[diff[1]])] += 1
    took = time.time() - started
    part = {
        "all": "",
        "tune": ", tune part (before the last %g days)" % args.cut_days,
        "test": ", test part (the last %g days, kept apart)" % args.cut_days,
    }[args.part]
    print(
        "Router replay: %d prompts a person typed, last %g days%s, %d transcript files read "
        "(%.0f s). Fleet at each prompt: median %d sessions."
        % (
            len(fleet_sizes),
            args.days,
            part,
            stats["files"],
            took,
            sorted(fleet_sizes)[len(fleet_sizes) // 2] if fleet_sizes else 0,
        )
    )
    print(
        "Left out: "
        + ", ".join(
            "%s %d" % (k.split(":", 1)[1], v)
            for k, v in sorted(stats.items())
            if k.startswith("dropped:")
        )
    )
    print(
        "Columns: sent✓ sent to the right place; first? held, right place first; top3 held,"
        " right place 2nd/3rd; WRONG sent elsewhere; new! a new session though one fitted."
    )
    if "started" in scorers:
        print(
            "\nA moment after a first prompt started the session in focus: %d prompts%s"
            % (
                JUST_STARTED["prompts"],
                "".join(
                    "\n  %s: %s: %d" % (k, g, v)
                    for (k, g), v in sorted(
                        (x, v) for x, v in JUST_STARTED.items() if x != "prompts"
                    )
                ),
            )
        )
    if diff:
        print(
            "\nChanged from %s to %s: %d prompts%s"
            % (
                diff[0],
                diff[1],
                sum(changed.values()),
                "".join(
                    "\n  %s: %s -> %s: %d" % (k, g0, g1, v)
                    for (k, g0, g1), v in sorted(changed.items())
                ),
            )
        )
    for name in scorers:
        print("\n[%s]" % name)
        print(table(by[name]))
        if name in tilec:
            print("tile hint: " + ", ".join("%s %d" % kv for kv in tilec[name].items()))
        if disagree[name]:
            print(
                "disagreements (by number, for a hand count with --show N): "
                + " ".join(str(x) for x in disagree[name][:80])
            )
    return 0


def public(scorers, parts=("held_out", "dev", "unseen")) -> int:
    from tests.unit import router_fleet_corpus as corpus

    for part in parts:
        cases = getattr(corpus, part.upper(), [])
        if not cases:
            continue
        by = {name: collections.defaultdict(collections.Counter) for name in scorers}
        fleet = corpus.fleet_for() if topics is not None else None
        for c in cases:
            rows = corpus.rows(c)
            for name, fn in scorers.items():
                a = fn(c["text"], rows, c.get("here") or "", corpus.NOW, fleet)
                by[name][c["kind"]][grade(c["truth"], a)] += 1
        for name in scorers:
            print("\n[%s / %s: %d prompts]" % (name, part, len(cases)))
            print(table(by[name]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
