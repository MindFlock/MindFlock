"""The preview at the scale of one real computer, as the replay of its
prompts counted it (counts only): 187 sessions listed, 88 alive, in 12
projects; 235 session records holding about 50,000 words and 500 prompts;
a full send history (200); and lines typed in the replay's proportions by
length (8% up to 40 characters, 56% from 41 to 1000, 36% over 1000).
Invented names and words.

The bar (the lead, after the replay measured 1.3 s, then 88 ms, at p95 for
41-1000 characters): under 25 ms p95 on the CPU clock for every length,
both in the top box (Best place) and in Home talking to one session, asked
at every pause in typing (``POST /api/dispatch/preview``, no model). The
25 ms is this machine's: the bar is a share of a calibration loop measured
in the same run (:data:`P95_PER_CALIB`), so a slower runner gets a bar as
much higher as it is slower at the same work.
"""

from __future__ import annotations

import random
import time

import pytest
from fastapi.testclient import TestClient

from tests._timing import calibration_ms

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
#: The p95 bar as a share of the calibration loop (tests/_timing.py
#: ``calibration_ms``) measured in the same test, as in test_router_seamless:
#: 25 ms on this machine, where the loop takes 31 ms (the bar this test had
#: as a fixed 25 ms). GitHub's runner is about 2.7 times slower at every
#: bucket, the shortest lines too (p50 11.5 ms there for 4.0 here): the
#: machine, not the code. A runner slower at the same work gets a bar to
#: match, never a code path that got slower.
P95_PER_CALIB = 0.8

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
    return {
        "client": TestClient(server.app),
        "rows": rows,
        "lines": lines,
        "now": now,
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


def measure(client, rows, lines, talking: bool):
    """Each line's cheapest of :data:`PASSES` previews on this process's
    CPU clock (a pause from elsewhere, a full garbage collection or a move
    to a slower core lands on one pass, not every pass of a line). With
    ``talking``, Home's field talks to the session the line is typed into
    (``target``). After each line it is sent there, as a person goes on."""
    from backend.web.core import prompt_router as pr
    from backend.web.core import session_topics as st

    rnd = random.Random(5)
    alive = [r["title"] for r in rows if r["status"] != "closed"]
    best = [float("inf")] * len(lines)
    for _pass in range(PASSES):
        here = rnd.choice(alive)
        for i, text in enumerate(lines):
            body = {"text": text}
            if talking:
                body["target"] = here
            c0 = time.process_time()
            r = client.post("/api/dispatch/preview", json=body)
            best[i] = min(best[i], (time.process_time() - c0) * 1000)
            assert r.status_code == 200, r.text
            pr.record(
                {"text": text, "target": here, "how": "dispatch", "status": "sent"}
            )
            st.update(here, lambda rec, t=text: st.note_prompt(rec, t, time.time()))
            if len(text) > 40 and rnd.random() < 0.6:
                here = rnd.choice(alive)  # on to another session
    by = {"up to 40": [], "41-1000": [], "over 1000": []}
    for text, took in zip(lines, best):
        by[_bucket(text)].append(took)
    return best, by


# message_kind's name finder tries a slip of every session's name at every
# typed word (its own file: the change was sent as a patch, adding
# ``_may_name``). Without it this fleet's 41-1000 lines are about twice as
# slow.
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
    report, worst = [], 0.0
    before = calibration_ms()
    for talking in (False, True):
        best, by = measure(client, rows, lines, talking)
        p = {k: _p95(v) for k, v in by.items()}
        worst = max([worst, _p95(best)] + list(p.values()))
        report.append(
            "%s: p95 %.1f; %s"
            % (
                "talking to one" if talking else "best place",
                _p95(best),
                ", ".join(
                    "%s n=%d p50 %.1f p95 %.1f"
                    % (k, len(v), sorted(v)[len(v) // 2] if v else 0, p[k])
                    for k, v in by.items()
                ),
            )
        )
        for took, text in sorted(zip(best, lines), reverse=True)[:3]:
            report.append(
                "  %.1f ms  %d chars  %r"
                % (took, len(text), text[:60].replace("\n", " "))
            )
    # Measured again after: a machine busy during the run is slower at both,
    # and the slower of the two sets the bar.
    calib = max(before, calibration_ms())
    bar = P95_PER_CALIB * calib
    report.append("calibration %.1f ms, bar %.1f ms" % (calib, bar))
    print("\n".join(report))
    assert worst < bar, "\n".join(report)
