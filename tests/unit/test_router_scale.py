"""The preview at the scale of one real computer, as the replay of its
prompts counted it (counts only): 187 sessions listed, 88 alive, in 12
projects; 235 session records holding about 50,000 words and 500 prompts;
a full send history (200); and lines typed in the replay's proportions by
length (8% up to 40 characters, 56% from 41 to 1000, 36% over 1000).
Invented names and words.

The bar (the lead, after the replay measured 1.3 s, then 88 ms, at p95 for
41-1000 characters) was under 25 ms p95 on the CPU clock for every length.
It is now two bars per length (:data:`P50_PER_YARD`, :data:`P95_PER_YARD`),
both in the top box (Best place) and in Home talking to one session, asked
at every pause in typing (``POST /api/dispatch/preview``, no model): the
router's own work on the middle line held close to what it takes today, so
a slower path fails, and the whole preview's slowest lines under about
50 ms, so no one waits. Both are
shares of the same kind of work timed beside each preview
(``tests/_timing.py`` ``fleet_work_ms``), so a runner slower at this work,
for its CPU or for a neighbour on the core, gets bars as much higher.
"""

from __future__ import annotations

import random
import time
import warnings

import pytest
from fastapi.testclient import TestClient

from tests._timing import fleet_work_ms

#: Words the invented sessions and lines are made of.
WORDS = """
account accounts admin alert alerts api app archive audit auth avatar backup
badge balance banner batch billing blog board bookmark bot branch broker
budget build bundle button cache calendar campaign canvas card carousel cart
catalog chart chat checkout client cluster color comment config consent
contact cookie coupon cron csv dashboard data date deploy diff digest
discount dns docs domain draft driver editor email embed endpoint error
event export feed field filter flag font footer form gallery gateway graph
grid header health hook icon import index inventory invoice job journal
kanban key label language layout ledger limit link list locale log login
mail map menu merge metric migration mobile modal model monitor nav note
notify oauth onboarding order page pager parser password payment pdf
permission photo pipeline plan plugin poll preview price print profile
proxy push query queue quota rate receipt redirect refund region release
render report request retry review role route runner sandbox scheduler
schema search secret session settings shipping sidebar signup sitemap
slack slider snapshot sort spam split staging status storage
stripe style subscription survey sync table tag tax template tenant test
theme thumbnail ticket timeline timer token toast tooltip tracker
translation trial upload usage user vendor video viewer vote wallet webhook
widget wiki worker zip
""".split()
VERBS = """fix add remove rename move update check test build ship merge split
cache sort show hide speed limit retry log track export import migrate
""".split()
FOLLOW = [
    "yes",
    "continue",
    "do that",
    "ok go ahead",
    "commit it",
    "1",
    "2",
    "no",
    "looks good, ship it",
    "why did that fail?",
    "run the tests again",
    "try again",
    "now push it",
    "merge it",
    "keep going",
    "fix it",
    "great",
    "what's left?",
    "do the next one",
    "sounds good",
    "and the empty case too",
    "make it smaller on mobile",
    "same for the other page",
    "use the second option",
]
PROJECTS = [
    "acme-api",
    "acme-web",
    "shop",
    "handbook",
    "infra",
    "tinyml",
    "notes-app",
    "billing",
    "mobile",
    "ops-tools",
    "data-lake",
    "design-kit",
]
#: The scale of one real computer, counted by the replay
#: (``replay_counts.py``, counts only): at most 187 sessions listed, 88 of
#: them alive; 235 session records holding 49,500 words (distinct per
#: session, summed) and 511 prompts; a full send history (200).
N_ROWS = 187
N_ALIVE = 88
N_RECORDS = 235
N_HISTORY = 200
#: Typed lines in the replay's proportions by length: 156 up to 40
#: characters, 1126 from 41 to 1000, 712 over 1000 (of 1994).
N_LINES = 300
SHARE_SHORT, SHARE_MID = 0.08, 0.56
PASSES = 3


class RouterScaleReport(UserWarning):
    """The scale preview's measurement: the loop's ms and every share."""


#: The yardstick (``fleet_work_ms``) runs once every this many previews, in
#: the passes; each preview is read against the two runs either side of it.
YARD_EVERY = 5
#: The bars, as shares of the yardstick: each line's ms over the mean of
#: the two yardstick runs either side of it, the median of the passes. The
#: yardstick is the router's own kind of work (a line's words looked up in
#: every record of a fleet through small functions), about as long as a
#: preview (about 9 ms on the machine the bars were set on), so what slows
#: one slows the other.
#:
#: Until 2027-01-01 the yardstick was ``calibration_ms``, a 31 ms loop of
#: regexes and difflib over a 12-word line, timed every 50 previews, held
#: in the fastest cache, and the p50 read the whole preview. On six Linux
#: runs the router took 18-25 ms (best place, 41-1000 p50) while that loop
#: took 38-78 ms: the share ran 0.33-0.54, and the run whose loop was
#: fastest failed a bar of 0.48 with the router in the middle of its range.
#:
#: * p50, the regression guard, reads the router's own work: the preview's
#:   ``_split`` (all ``prompt_router`` decides) on the clock of the thread
#:   it runs on, without the web framework and the test client. Those are
#:   about half of a long line's 5 ms, and a busy machine slows them more
#:   than it slows the yardstick: read with them, a busy run and a router
#:   twice as slow came within 10% of each other. For the lines the router
#:   really works on (41 to 1000 characters, over 1000), each way its own
#:   bar. Lines up to 40 characters have no p50 bar (about 2 ms of router).
#: * p95, "a person never waits", reads the whole preview: 5.5 yardsticks,
#:   about 50 ms here, every length (41-1000 at worst 2.9 of a yardstick,
#:   about 27 ms, under load).
#:
#: Set 2027-01-01 (p50; best place 41-1000 / over 1000, talking 41-1000 /
#: over 1000): quiet 0.68 / 0.31, 0.47 / 0.33; on the efficiency cores,
#: where everything takes five times as long, 0.66 / 0.30, 0.40 / 0.28; the
#: worst of 20 runs with ``yes > /dev/null`` on two cores and the machine
#: otherwise busy 0.82 / 0.43, 0.54 / 0.43. With all of ``_split`` costing
#: twice its CPU (the same code twice as slow): 1.48 / 0.70, 0.94 / 0.68
#: quiet, 1.50 / 0.74, 0.95 / 0.75 busy. Each bar sits halfway between the
#: worst busy run and the router twice as slow (their geometric mean): the
#: busy run at 0.75-0.79 of it, twice as slow at 1.26-1.34 of it.
#:
#: A passing run says how much room it had: the yardstick's ms and every
#: share, as a :class:`RouterScaleReport` warning in the run's warnings
#: summary.
P50_PER_YARD = {
    "best place": {"41-1000": 1.10, "over 1000": 0.55},
    "talking to one": {"41-1000": 0.70, "over 1000": 0.54},
}
P95_PER_YARD = 5.5

#: Each project's own words (its components, fields, flags): invented from
#: syllables, 2000 of them. With the 330 words above only, every session's
#: record held 40% of all words and each typed line matched 196 sessions in
#: 200; a real fleet's words run to thousands, a rare one in a few sessions.
SYLLABLES = "ka lo mi ne su ta vo ri pe da zu fa go hi ju".split()


def _own_words(n: int = 2000):
    rnd = random.Random(3)
    out = set()
    while len(out) < n:
        out.add("".join(rnd.choice(SYLLABLES) for _ in range(rnd.randint(2, 3))))
    return sorted(out)


OWN = _own_words()

#: The small words between, as a person writes ("fix the cache so it …").
GLUE = """the the the a a to to so it it is and and in on for of with when
that this so we can should not after before""".split()


def _sentence(rnd: random.Random, n: int, names=()) -> str:
    """``n`` words that read like a line of work: a verb, then about half
    small words; now and then a session's name in it."""
    words = [rnd.choice(VERBS)]
    while len(words) < n:
        x = rnd.random()
        words.append(
            rnd.choice(GLUE) if x < 0.45 else rnd.choice(WORDS if x < 0.8 else OWN)
        )
    if names and rnd.random() < 0.3:
        words.insert(rnd.randint(1, len(words)), rnd.choice(names))
    return " ".join(words).capitalize() + "."


def _ident(rnd: random.Random) -> str:
    """A name from code: snake_case, camelCase or a file."""
    a, b = rnd.choice(WORDS + OWN), rnd.choice(WORDS)
    x = rnd.random()
    if x < 0.4:
        return "%s_%s" % (a, b)
    if x < 0.7:
        return a + b.capitalize()
    return "%s/%s.%s" % (a, b, rnd.choice(("py", "ts", "tsx", "go", "md")))


def _typed(rnd: random.Random, size: int, names=()) -> str:
    """A prompt of about ``size`` characters, as typed into a session:
    sentences with code names in them, now and then a list on its own
    lines, a path or a session's name."""
    listed = size > 160 and rnd.random() < 0.3
    parts = []
    while sum(len(x) + 1 for x in parts) < size:
        line = _sentence(rnd, rnd.randint(6, 16), names)
        if rnd.random() < 0.35:
            line = line[:-1] + " in `%s`." % _ident(rnd)
        if rnd.random() < 0.08:
            line = line[:-1] + " (see /home/me/src/%s/%s)." % (
                rnd.choice(PROJECTS),
                _ident(rnd),
            )
        parts.append(("- " + line) if listed and parts else line)
    if listed:
        parts[0] = parts[0][:-1] + ":"
        return "\n".join(parts)
    return " ".join(parts)


def _length(rnd: random.Random) -> int:
    """A line's length in the replay's buckets."""
    x = rnd.random()
    if x < SHARE_SHORT:
        return 0
    if x < SHARE_SHORT + SHARE_MID:
        y = rnd.random()
        return (
            rnd.randint(41, 200)
            if y < 0.5
            else rnd.randint(200, 500 if y < 0.8 else 980)
        )
    return rnd.randint(1100, 6000)


def fleet(now: float):
    """``(rows, projects, lines)``: the sessions as Dispatch lists them,
    their records in the store, the send history, and the lines to type."""
    from backend.web.core import prompt_router as pr
    from backend.web.core import session_topics as st

    rnd = random.Random(11)
    rows, titles = [], []
    while len(titles) < N_RECORDS:
        title = "%s-%s" % (rnd.choice(WORDS), rnd.choice(WORDS + OWN))
        if title not in titles:
            titles.append(title)
    names = [t for t in titles[:N_ROWS]]
    for n, title in enumerate(titles):
        project = PROJECTS[n % len(PROJECTS)]
        path = "/home/me/src/%s/.worktrees/%s" % (project, title)
        head = _sentence(rnd, 6, (title.replace("-", " "),))
        reply = " ".join(_sentence(rnd, 12) for _ in range(rnd.randint(1, 4)))
        since = now - rnd.random() * 3 * 86400
        rec = st.blank()
        # Two prompts kept a session, as on the real computer (511 in
        # 235), the words of all it was told (about 210 a session).
        for _ in range(rnd.randint(1, 3)):
            st.note_prompt(
                rec,
                _typed(rnd, rnd.randint(250, 1500), names),
                since - rnd.random() * 86400,
            )
        for k in range(rnd.randint(1, 5)):
            said = " ".join(_sentence(rnd, 12) for _ in range(rnd.randint(2, 6)))
            st.note_said(rec, said, since - k * 600)
        st.note_said(rec, reply, since)
        for _ in range(rnd.randint(2, 8)):
            st.note_file(
                rec,
                rnd.choice("er"),
                "%s/src/%s/%s.py" % (path, rnd.choice(WORDS), rnd.choice(WORDS)),
                since,
            )
        st.update(title, lambda r, rec=rec: r.update(rec))
        if n >= N_ROWS:
            continue  # remembered, no longer listed
        row = {
            "title": title,
            "path": path,
            "repo": project,
            "branch": "me/" + title,
            "task_headline": head,
            "last_turn": reply[-300:],
            "activity": "working" if rnd.random() < 0.1 else "idle",
            "activity_since": since,
            "status": "running",
        }
        if n >= N_ALIVE:
            row.update(
                activity="closed",
                status="closed",
                closed={"id": title + "-1", "at": since},
            )
        rows.append(row)
    for i in range(N_HISTORY):
        pr.record(
            {
                "text": _typed(rnd, rnd.randint(30, 300)),
                "target": rnd.choice(rows[:N_ALIVE])["title"],
                "how": "dispatch",
                "status": "sent",
                "confidence": "high",
            },
            now=now - (N_HISTORY - i) * 30,
        )
    lines = []
    for _ in range(N_LINES):
        size = _length(rnd)
        if not size:
            lines.append(rnd.choice(FOLLOW))
        elif size <= 1000:
            lines.append(_typed(rnd, size, names)[:1000])
        else:
            lines.append(
                "\n".join(
                    _sentence(rnd, rnd.randint(8, 18), names) for _ in range(size // 80)
                )
            )
    projects = [{"path": "/home/me/src/" + p, "name": p} for p in PROJECTS]
    return rows, projects, lines


def stats():
    """What the stores hold, counted as the replay counts it."""
    from backend.web.core import prompt_router as pr
    from backend.web.core import session_topics as st

    recs = (st._load() or {}).get("records") or {}
    return {
        "records": len(recs),
        "words": sum(
            len(r.get("words") or {}) + len(r.get("said") or {}) for r in recs.values()
        ),
        "kept": sum(len(r.get("asked") or ()) for r in recs.values()),
        "sends": len(pr.state()["items"]),
    }


@pytest.fixture
def scale(monkeypatch):
    from backend.web import server
    from backend.web.core import repo_guess as rg
    from backend.web.routes import dispatch as rt

    now = time.time()
    rows, projects, lines = fleet(now)
    history = [
        {
            "title": r["title"],
            "task": r["task_headline"],
            "repo": r["path"].split("/.worktrees/")[0],
            "general": False,
            "at": r["activity_since"],
        }
        for r in rows
    ]

    def guess(text):
        g = rg.guess(
            text,
            [p["path"] for p in projects],
            history,
            readme_of=lambda p: rg.words(p.rsplit("/", 1)[-1]),
            now=now,
        )
        if not isinstance(g, dict):
            return None
        out = {k: g.get(k) for k in ("kind", "path", "name", "why")}
        out["confident"] = g.get("confident") is True
        return out

    monkeypatch.setattr(rt, "_session_rows", lambda request: [dict(r) for r in rows])
    monkeypatch.setattr(rt, "_computers", lambda: [])
    monkeypatch.setattr(rt, "_guess", guess)
    monkeypatch.setattr(rt, "_likely", lambda rows: None)
    monkeypatch.setattr(rt, "_projects", lambda: projects)
    # The router's own work, on the clock of the thread it runs on: the
    # preview's ``_split`` (everything ``prompt_router`` decides), without
    # the web framework and the test client around it.
    router = {"ms": 0.0}
    split = rt._split

    def timed(*a, **k):
        c0 = time.thread_time()
        try:
            return split(*a, **k)
        finally:
            router["ms"] += (time.thread_time() - c0) * 1000

    monkeypatch.setattr(rt, "_split", timed)
    return {
        "client": TestClient(server.app),
        "rows": rows,
        "lines": lines,
        "now": now,
        "router": router,
    }


def _named_is_filtered() -> bool:
    from backend.web.core import message_kind as _mk

    return hasattr(_mk, "_may_name")


def _bucket(text: str) -> str:
    return (
        "up to 40"
        if len(text) <= 40
        else ("41-1000" if len(text) <= 1000 else "over 1000")
    )


def _p95(xs):
    xs = sorted(xs)
    return xs[max(0, int(len(xs) * 0.95) - 1)] if xs else 0.0


def measure(client, rows, lines, talking: bool, router: dict):
    """Every line previewed once a pass, :data:`PASSES` passes, each preview
    on this process's CPU clock; and the yardstick (one run) every
    :data:`YARD_EVERY` previews and at the end, so a moment slowed by
    another process's load is slowed on both. With ``talking``, Home's field
    talks to the session the line is typed into (``target``). After each
    line it is sent there, as a person goes on. ``[{"took": [ms per line],
    "router": [of it, the router's own ms, per line], "yard": [the
    yardstick's ms either side of each line, their mean]}]``, one per
    pass."""
    from backend.web.core import prompt_router as pr
    from backend.web.core import session_topics as st

    rnd = random.Random(5)
    alive = [r["title"] for r in rows if r["status"] != "closed"]
    passes = []
    for _pass in range(PASSES):
        took, own, runs = [], [], []
        here = rnd.choice(alive)
        for i, text in enumerate(lines):
            if i % YARD_EVERY == 0:
                runs.append(fleet_work_ms())
            body = {"text": text}
            if talking:
                body["target"] = here
            router["ms"] = 0.0
            c0 = time.process_time()
            r = client.post("/api/dispatch/preview", json=body)
            took.append((time.process_time() - c0) * 1000)
            own.append(router["ms"])
            assert r.status_code == 200, r.text
            pr.record(
                {"text": text, "target": here, "how": "dispatch", "status": "sent"}
            )
            st.update(here, lambda rec, t=text: st.note_prompt(rec, t, time.time()))
            if len(text) > 40 and rnd.random() < 0.6:
                here = rnd.choice(alive)  # on to another session
        runs.append(fleet_work_ms())
        yard = [
            (runs[i // YARD_EVERY] + runs[i // YARD_EVERY + 1]) / 2
            for i in range(len(lines))
        ]
        passes.append({"took": took, "router": own, "yard": yard, "runs": runs})
    return passes


def _median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0.0


# message_kind's name finder tries a slip of every session's name at every
# typed word (its own file: the change was sent as a patch, adding
# ``_may_name``). Without it this fleet's 41-1000 lines were about twice as
# slow; since then the rest of the path has grown cheaper, and without it
# the whole preview is about 1.2 times as slow (2027-01-01), the router's
# own work enough to fail its p50 bar (1.06 of it).
@pytest.mark.xfail(
    not _named_is_filtered(),
    reason="needs message_kind's name pre-filter (_may_name)",
    strict=True,
)
def test_the_preview_stays_quick_at_a_real_computers_scale(scale):
    client = scale["client"]
    lines, rows = scale["lines"], scale["rows"]
    got = stats()
    print(
        "\nscale: %d listed, %d alive; %s"
        % (len(rows), sum(r["status"] != "closed" for r in rows), got)
    )
    assert got["records"] == N_RECORDS and got["sends"] == N_HISTORY
    assert 40000 <= got["words"] <= 60000 and 350 <= got["kept"] <= 700, got
    # A running server has its modules loaded and its stores read.
    client.post("/api/dispatch/preview", json={"text": "warm up"})
    report, worst = [], {}
    buckets = ("up to 40", "41-1000", "over 1000")
    for talking in (False, True):
        way = "talking to one" if talking else "best place"
        passes = measure(client, rows, lines, talking, scale["router"])
        # Each line against the yardstick beside it, the median of the
        # passes: the p50 reads the router's own work (the regression
        # guard), the p95 the whole preview (what a person waits for). The
        # ms, for the report: each pass's bucket p50 and p95, their median.
        of = {"p50": "router", "p95": "took"}
        per_line = {
            st: [
                _median([p[key][i] / p["yard"][i] for p in passes])
                for i in range(len(lines))
            ]
            for st, key in of.items()
        }
        shares, ms = {}, {}
        for k in buckets:
            mine = {
                st: [x for x, t in zip(per_line[st], lines) if _bucket(t) == k]
                for st in of
            }
            shares[k] = {"p50": _median(mine["p50"]), "p95": _p95(mine["p95"])}
            for one in passes:
                for st, key, how in (("p50", "router", _median), ("p95", "took", _p95)):
                    v = [x for x, t in zip(one[key], lines) if _bucket(t) == k]
                    ms.setdefault((k, st), []).append(how(v))
        yards = [_median(p["runs"]) for p in passes]
        yard = _median(yards)
        parts = []
        for k in buckets:
            got = shares[k]
            bars = {"p50": P50_PER_YARD[way].get(k), "p95": P95_PER_YARD}
            for st in ("p50", "p95"):
                if bars[st] is not None:
                    worst["%s %s %s" % (way, k, st)] = got[st] / bars[st]

            def said(st):
                if bars[st] is None:
                    return "%s %.1f ms (%.3f of the yardstick, no bar)" % (
                        st,
                        _median(ms[(k, st)]),
                        got[st],
                    )
                return "%s %.1f ms (%.3f of the yardstick, bar %.2f: %.2f of it)" % (
                    st,
                    _median(ms[(k, st)]),
                    got[st],
                    bars[st],
                    got[st] / bars[st],
                )

            parts.append(
                "%s n=%d %s, %s"
                % (k, sum(_bucket(t) == k for t in lines), said("p50"), said("p95"))
            )
        report.append(
            "%s; yardstick %.1f ms (passes %s); p50 the router's own work,"
            " p95 the whole preview:\n  %s"
            % (way, yard, "/".join("%.1f" % c for c in yards), "\n  ".join(parts))
        )
        slowest = [min(p["took"][i] for p in passes) for i in range(len(lines))]
        for took, text in sorted(zip(slowest, lines), reverse=True)[:3]:
            report.append(
                "  %.1f ms  %d chars  %r"
                % (took, len(text), text[:60].replace("\n", " "))
            )
    top = max(worst, key=worst.get)
    report.append("worst share of its bar %.2f (%s)" % (worst[top], top))
    print("\n".join(report))
    # Shown in the warnings summary of a passing run too (a pass's output
    # is not), so a runner's log says how much room the pass had.
    warnings.warn(RouterScaleReport("\n".join(report)))
    # Every bucket, both ways: the router's p50 under its bar (the
    # regression guard) and the whole preview's p95 under the never-waits
    # bar.
    assert worst[top] < 1.0, "\n".join(report)
