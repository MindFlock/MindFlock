"""What each session is about (core.session_topics) and the one scorer
behind ``POST /api/router/fits``, ``/elsewhere``, Dispatch and the top box.

The invented fleet (tests/unit/router_fleet_corpus.py) holds 14 sessions on 3
computers; HELD_OUT was written before the scorer changed.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.web.core import prompt_router as pr
from backend.web.core import session_topics as st

from . import router_fleet_corpus as C
from tests._timing import cheapest
from tests import short_tmp


def _rows():
    recs = {f["name"]: f["topics"] for f in C.fleet_for()}
    return [dict(r, topics=recs[r["title"]]) for r in C.rows()]


def _grade(case, rows):
    with st.context(here=case["here"], now=C.NOW, signals_={}):
        pieces = pr.split(case["text"], rows, settings={"model": "words"})
    first = pieces[0]
    sent = [
        p["to"].get("title")
        for p in pieces
        if (p.get("to") or {}).get("kind") == "session"
    ]
    if any(t != case["truth"] for t in sent):
        return "wrong"
    places = [first["to"]] if first.get("to") else list(first.get("choices") or [])
    names = [
        p.get("title", "") if p.get("kind") in ("session", "new") else "?"
        for p in places
    ]
    names = ["" if p.get("kind") == "new" else n for p, n in zip(places, names)]
    if names and names[0] == case["truth"]:
        return "first"
    return "top3" if case["truth"] in names[:3] else "missed"


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #
def test_a_record_keeps_words_and_a_gist_never_the_text_or_a_secret():
    rec = st.note_prompt(
        st.blank(),
        "the csv header is wrong, use token ghp_abcdefghijklmnopqrstuvwxyz0123456789 ok",
        100.0,
    )
    assert "csv" in rec["words"] and "header" in rec["words"]
    assert rec["asked"] == [[100.0, "csv header wrong"]] or rec["asked"][0][
        1
    ].startswith("csv header")
    dumped = repr(rec)
    assert "ghp_" not in dumped and "abcdefghijklmnop" not in dumped
    assert "is wrong, use" not in dumped


def test_a_record_is_bounded():
    rec = st.blank()
    for i in range(200):
        st.note_prompt(rec, "word%dx thing%dy alpha%dz" % (i, i, i), float(i))
        st.note_file(rec, "e", "src/f%d.py" % i, float(i))
    # Rare words (each here is in one record) are kept up to RARE_MAX, the
    # newest; common ones up to WORDS_MAX.
    assert len(rec["words"]) <= st.WORDS_MAX + st.RARE_MAX
    assert len([w for w in rec["words"] if st.common(w)]) <= st.WORDS_MAX
    assert "alpha199z" in rec["words"]
    assert len(rec["asked"]) <= st.ASKED_MAX
    assert len(rec["files"]) <= st.FILES_MAX
    assert rec["asked"][-1][0] == 199.0  # the newest stay


def test_the_store_follows_rename_close_and_delete(tmp_path):
    st.update(
        "csv-export", lambda r: st.note_prompt(r, "csv header order", time.time())
    )
    st.rename_session("csv-export", "invoice-export")
    assert st.record("csv-export") is None
    assert "csv" in st.record("invoice-export")["words"]
    st.on_removed("invoice-export", kept=True)
    assert st.record("invoice-export")["closed_at"] > 0  # kept for a follow-up
    st.update("other", lambda r: st.note_prompt(r, "other words here", time.time()))
    st.on_removed("other", kept=False)
    assert st.record("other") is None  # deleted: gone
    st.reset()
    assert "csv" in st.record("invoice-export")["words"]  # it was saved


def test_a_closed_record_goes_after_14_days():
    st.update("old", lambda r: st.note_prompt(r, "old words", 1.0))
    with st._LOCK:
        st._load()["records"]["old"]["closed_at"] = time.time() - 15 * 86400
        st._save()
    assert st.record("old") is None


def test_the_device_link_carries_records_and_browsers_never_get_them():
    st.update("csv-export", lambda r: st.note_prompt(r, "csv header", 5.0))
    rows = [{"title": "csv-export"}, {"title": "rig::trainer", "topics": {"words": {}}}]
    sent = st.attach(rows)
    assert sent[0]["topics"]["words"]
    assert "topics" not in rows[0]  # copies
    assert all("topics" not in r for r in st.without(sent))


def test_a_row_without_a_record_still_counts_on_its_own_facts():
    rows = [
        {
            "title": "rig::trainer",
            "device": "rig",
            "task_headline": "Sweep the learning rate",
        },
        {"title": "rig::other", "device": "rig", "task_headline": "Write the docs"},
    ]
    ranked = st.rank("the learning rate sweep diverges", rows, here="", now=C.NOW)
    assert ranked[0]["row"]["title"] == "rig::trainer"
    assert ranked[0]["why"] == "It works on “Sweep the learning rate”"


# --------------------------------------------------------------------------- #
# The scorer
# --------------------------------------------------------------------------- #
def test_why_is_a_fact_from_the_record():
    rows = _rows()
    got = st.fits("that csv header thing, customer id first", rows, now=C.NOW)
    assert got["fits"][0]["title"] == "csv-export"
    assert got["fits"][0]["why"].startswith("You wrote to it about “csv header")
    assert got["fits"][0]["why"].endswith(" 20 min ago")
    got = st.fits("limiter.py returns 500 instead of 429", rows, now=C.NOW)
    assert got["fits"][0]["why"].startswith("It changed src/middleware/limiter.py")
    got = st.fits("pr 41 needs the changelog line", rows, now=C.NOW)
    assert got["fits"][0]["why"] == "Its PR is #41, Invoice export as CSV"
    for f in got["fits"]:
        assert "shares words" not in f["why"]


def test_fits_answers_the_contract():
    rows = _rows()
    got = st.fits("Header.tsx sticky on scroll pls", rows, here="dark-mode", now=C.NOW)
    assert set(got) == {"fits", "here_fits", "new"}
    assert len(got["fits"]) <= 3
    top = got["fits"][0]
    assert set(top) == {"title", "name", "computer", "state", "sure", "why", "score"}
    assert (top["title"], top["name"], top["computer"]) == (
        "mac-mini::header-nav",
        "header-nav",
        "mac-mini",
    )
    assert top["sure"] == "yes" and got["here_fits"] is False
    assert st.fits("port the image resizer to rust", rows, now=C.NOW)["new"] is True


def test_want_tile_answers_only_when_sure_and_here_does_not_fit():
    rows = _rows()
    sure = st.fits(
        "Header.tsx sticky on scroll pls",
        rows,
        here="dark-mode",
        want="tile",
        now=C.NOW,
    )
    assert [f["title"] for f in sure["fits"]] == ["mac-mini::header-nav"]
    stays = st.fits(
        "make it remember the choice after a reload",
        rows,
        here="dark-mode",
        want="tile",
        now=C.NOW,
    )
    assert stays["fits"] == []
    unsure = st.fits(
        "the dashboard thing", rows, here="csv-export", want="tile", now=C.NOW
    )
    assert unsure["fits"] == []


def test_want_new_offers_a_closed_session_and_place_does_not():
    rows = _rows()
    text = "update the readme install steps, the env vars in the api guide changed"
    new = st.fits(text, rows, want="new", now=C.NOW)
    assert new["fits"][0]["title"] == "docs-refresh"
    assert new["fits"][0]["state"] == "closed"
    place = st.fits(text, rows, want="place", now=C.NOW)
    assert "docs-refresh" not in [f["title"] for f in place["fits"]]


def test_a_slip_still_finds_the_session():
    rows = _rows()
    got = st.fits("the exprot of invoces times out", rows, now=C.NOW)
    assert got["fits"][0]["title"] == "csv-export"


def test_a_correction_moves_the_next_score():
    rows = _rows()
    text = "the dashboard header looks off"
    before = {
        f["row"]["title"]: f["score"]
        for f in st.rank(text, rows, here="", now=C.NOW, learned={})
    }
    st.learn(text, away="mac-mini::perf-dashboard", to="mac-mini::header-nav")
    after = {
        f["row"]["title"]: f["score"] for f in st.rank(text, rows, here="", now=C.NOW)
    }
    assert after["mac-mini::header-nav"] > before["mac-mini::header-nav"]
    assert after["mac-mini::perf-dashboard"] < before["mac-mini::perf-dashboard"]
    st.clear_signals()
    assert st.signals() == {}


def test_signals_are_bounded():
    for i in range(st.SIGNALS_MAX):
        st.learn("alpha%d beta%d" % (i, i), away="a", to="b")
    assert len(st.signals()) <= st.SIGNALS_MAX


def test_fits_is_fast_on_30_sessions():
    base = _rows()
    rows = []
    for i in range(30):
        r = dict(base[i % len(base)])
        r["title"] = "%s-%d" % (r["title"], i)
        rows.append(r)
    st.fits("warm up the cache once", rows, now=C.NOW)
    # Each text's CPU cost, the best of three (tests/_timing.py).
    took = [
        cheapest(lambda: st.fits(text, rows, here=rows[0]["title"], now=C.NOW))
        for text in (
            "the csv exprot times out for big acounts again",
            "Header.tsx sticky on scroll pls and also the toggle flickers",
            "write a k6 load test for the public api",
        )
    ]
    assert max(took) < 0.05, took


# --------------------------------------------------------------------------- #
# The router on the invented fleet
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("part", ["HELD_OUT", "DEV"])
def test_the_invented_fleet_is_placed_well_and_never_wrong(part):
    rows = _rows()
    grades = [_grade(c, rows) for c in getattr(C, part)]
    n = len(grades)
    assert grades.count("wrong") == 0
    assert grades.count("first") / n >= 0.75, grades
    assert (grades.count("first") + grades.count("top3")) / n >= 0.85


def test_a_session_spoken_of_in_a_long_message_is_asked_not_sent():
    rows = _rows()
    text = (
        'ok so looking at what "flaky-ci" found, the refunds test depends on order, '
        "i think we should hold the release until that is sorted and also tell the "
        "team in the channel what happened and why it took so long to find it"
    )
    with st.context(here="csv-export", now=C.NOW, signals_={}):
        (piece,) = pr.split(text, rows, settings={"model": "words"})[:1]
    assert piece["to"] is None
    assert [c["title"] for c in piece["choices"]][:2] in (
        ["csv-export", "mac-mini::flaky-ci"],
        ["mac-mini::flaky-ci", "csv-export"],
    )


def test_a_new_one_like_a_session_is_not_that_session():
    rows = _rows()
    with st.context(here="csv-export", now=C.NOW, signals_={}):
        (piece,) = pr.split(
            "add a dark mode to the admin emails", rows, settings={"model": "words"}
        )
    assert piece["to"] is None
    assert piece["choices"][0]["kind"] == "new"


def test_a_busy_session_is_a_note_not_a_new_session():
    rows = _rows()  # login-fix is mid-turn
    with st.context(here="dark-mode", now=C.NOW, signals_={}):
        (piece,) = pr.split(
            "the login redirect is still broken on safari",
            rows,
            settings={"model": "words"},
        )
    assert (piece.get("to") or piece["choices"][0]).get("title") == "login-fix"


def test_a_question_names_three_sessions_at_most_each_with_its_own_fact():
    rows = _rows()
    with st.context(here="csv-export", now=C.NOW, signals_={}):
        (p,) = pr.split("it still doesnt work", rows, settings={"model": "words"})
    assert p["to"] is None
    sessions = [c for c in p["choices"] if c["kind"] == "session"]
    assert 1 <= len(sessions) <= pr.ASK_SESSIONS
    assert p["choices"][0]["title"] == "csv-export"  # it goes on: in focus first
    assert p["choices"][-1]["kind"] == "new"
    whys = [c["why"] for c in sessions]
    assert all(whys) and len(set(whys)) == len(whys), whys


def test_new_comes_first_when_no_session_shares_a_rare_word():
    rows = _rows()
    with st.context(here="csv-export", now=C.NOW, signals_={}):
        (p,) = pr.split(
            "the zebrafish importer needs a backoff", rows, settings={"model": "words"}
        )
    assert p["to"] is None
    assert p["choices"][0]["kind"] == "new"
    assert any(c["kind"] == "session" for c in p["choices"][1:])


def test_which_project_and_which_waiting_session_stay_as_asked():
    # Two "new" places (which project) or two sessions and no new (which of
    # the sessions waiting on you): not widened.
    p = {
        "to": None,
        "how": "words",
        "text": "x",
        "choices": [pr.place_session("a"), pr.place_session("b")],
    }
    assert pr._ask_three(dict(p), _rows(), lambda t: None)["choices"] == p["choices"]
    q = dict(
        p,
        choices=[
            {"kind": "new", "title": "x", "repo_path": "/r/a"},
            {"kind": "new", "title": "x", "repo_path": "/r/b"},
        ],
    )
    assert pr._ask_three(dict(q), _rows(), lambda t: None)["choices"] == q["choices"]


def _fleet_with(rec):
    """``zf`` with ``rec``; five others whose records hold "importer" too."""
    others = []
    for i in range(5):
        r = st.note_prompt(st.blank(), "the importer step %d" % i, C.NOW - 60)
        others.append({"title": "s%d" % i, "topics": r})
    return [{"title": "zf", "topics": rec}] + others


def test_every_word_fades_with_age_but_a_rare_one_still_finds_its_session():
    def ranked(text, at):
        rec = st.note_prompt(st.blank(), "the zebrafish importer", at)
        got = st.rank(text, _fleet_with(rec), here="", now=C.NOW, learned={})
        return got, next(f["evidence"] for f in got if f["row"]["title"] == "zf")

    month = C.NOW - 30 * 86400
    # A month old, a word counts less than today, rare or common (with 40
    # sessions open an old rare word at full weight beat the one in focus).
    assert ranked("zebrafish", month)[1] < ranked("zebrafish", C.NOW - 60)[1]
    assert ranked("importer", month)[1] < ranked("importer", C.NOW - 60)[1]
    # Only zf has "zebrafish": however old, it still leads.
    assert ranked("zebrafish", month)[0][0]["row"]["title"] == "zf"


def test_a_rare_word_stays_for_the_session_s_life():
    st.reset()  # the counts of which words are common start empty
    filler = " ".join("filler%d" % i for i in range(st.WORDS_MAX + 80))
    for _ in range(10):  # ten other sessions: every filler word is common
        st.note_prompt(st.blank(), filler, 5.0)
    rec = st.note_prompt(st.blank(), "the zebrafish importer", 1.0)
    st.note_prompt(rec, filler, 2.0)
    assert "zebrafish" in rec["words"]  # the oldest word, and rare: kept
    assert len([w for w in rec["words"] if st.common(w)]) == st.WORDS_MAX


def test_what_the_agent_said_it_did_counts():
    rec = st.note_said(
        st.blank(),
        "Done: the webhook retries now back off; see the queue worker.",
        C.NOW - 3600,
    )
    rows = [
        {"title": "hooks", "topics": rec},
        {"title": "theme", "task_headline": "Dark mode for the settings page"},
    ]
    top = st.rank(
        "the webhook retries are too slow", rows, here="theme", now=C.NOW, learned={}
    )[0]
    assert top["row"]["title"] == "hooks"
    assert top["why"].startswith("It wrote about"), top["why"]


def test_a_turn_end_reads_the_prompt_and_what_the_agent_said(monkeypatch):
    from types import SimpleNamespace

    from backend.web import server as srv
    from backend.web.core import code_map

    inst = SimpleNamespace(Title="hooks", Path="")
    monkeypatch.setitem(srv.ENGINE.instances, "hooks", inst)
    monkeypatch.setattr(
        srv, "_session_last_prompt_full_cached", lambda i: "make the webhook retry"
    )
    monkeypatch.setattr(
        srv,
        "_session_last_turn_cached",
        lambda i: "Done: webhook retries back off now.",
    )
    monkeypatch.setattr(code_map, "read_feed", lambda *a, **k: [])
    monkeypatch.setattr(srv._events, "sessions_snapshot", lambda: [])
    st.refresh("hooks", now=C.NOW)
    rec = st.record("hooks")
    assert "webhook" in rec["words"] and "webhook" in rec["said"]
    st.refresh("hooks", now=C.NOW + 5)  # the same turn twice counts once
    assert st.record("hooks")["said"]["webhook"][0] == 1


def test_full_records_still_answer_in_50_ms_for_30_sessions():
    import random

    rnd = random.Random(7)
    vocab = sorted(
        {
            "".join(
                rnd.choice("abcdefghijklmnopqrstuvwxyz")
                for _ in range(rnd.randint(5, 10))
            )
            for _ in range(20000)
        }
    )
    per = st.WORDS_MAX + st.RARE_MAX
    rows = []
    for i in range(30):
        rec = st.blank()
        rec["words"] = {w: [2, C.NOW - 3600] for w in rnd.sample(vocab, per)}
        rec["said"] = {w: [1, C.NOW - 3600] for w in rnd.sample(vocab, per)}
        rec["asked"] = [
            [C.NOW - k * 60, " ".join(rnd.sample(vocab, 6))]
            for k in range(st.ASKED_MAX)
        ]
        rec["files"] = {
            "src/m%d/f%d.py" % (i, k): ["e", 1, C.NOW] for k in range(st.FILES_MAX)
        }
        rec["at"] = C.NOW
        rows.append({"title": "s%d" % i, "task_headline": "task %d" % i, "topics": rec})
    st.rank("warm up", rows, now=C.NOW, learned={})

    def plain_work():
        """Dict and string work of the same kind, always the same amount:
        how fast this machine is at this moment."""
        t0 = time.perf_counter()
        d: dict = {}
        for k in range(3):
            for w in vocab:
                d[w[:4]] = max(d.get(w[:4], 0), len(w) + k)
        return time.perf_counter() - t0

    took, ref = [], []
    for _ in range(5):
        text = "the %s still %s after the %s change" % tuple(rnd.sample(vocab, 3))
        ref.append(plain_work())
        t0 = time.perf_counter()
        st.rank(text, rows, here="s0", now=C.NOW, learned={})
        took.append(time.perf_counter() - t0)
    # 50 ms, or on a machine slower than that at this moment (a shared CI
    # runner took 85 for what takes 17 here) as many times the plain work:
    # rank takes 2.7 times it, so on any machine one 2.6 times as slow as
    # now still fails.
    assert min(took) < max(0.05, 7 * min(ref)), (took, ref)


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch, tmp_path):
    from backend.web import server
    from backend.web.routes import dispatch as dp

    monkeypatch.setenv("MINDFLOCK_ROUTER_FILE", str(tmp_path / "router.json"))
    monkeypatch.setattr(dp, "_session_rows", lambda request: _rows())
    return TestClient(server.app)


def test_post_fits(client):
    r = client.post(
        "/api/router/fits",
        json={"text": "Header.tsx sticky on scroll pls", "here": "dark-mode"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["fits"][0]["title"] == "mac-mini::header-nav"
    assert body["here_fits"] is False
    assert (
        client.post(
            "/api/router/fits", json={"text": "x", "want": "everything"}
        ).status_code
        == 400
    )


def test_post_learn_and_clearing_recently_sent_forgets_it(client):
    r = client.post(
        "/api/router/learn",
        json={"text": "the dashboard header", "away": "a", "to": "b"},
    )
    assert r.status_code == 200 and st.signals()
    assert client.post("/api/router/learn", json={"text": "x"}).status_code == 400
    assert client.delete("/api/router").status_code == 200
    assert st.signals() == {}


def test_a_reason_shows_the_words_as_typed_not_their_stems():
    rows = [{"title": "billing-export"}, {"title": "docs-site"}]
    best = st.rank("fix the export rounding in billing", rows, here="", learned={})[0]
    assert best["row"]["title"] == "billing-export"
    assert best["why"] == "Its name says “export billing”"


def test_a_burst_of_sends_writes_the_store_once_now_and_once_after(monkeypatch):
    """Every send changed the store and the whole file was serialised each
    time, under the lock every preview reads under (test_router_scale spent
    68 of its 110 s there). A burst writes once at once and once when
    SAVE_EVERY_S is up; nothing is lost: a reset (a restart) reads the last."""
    import json
    import os

    from backend import fsutil

    writes = []
    real = fsutil.atomic_write_json

    def counted(path, obj, **kw):
        # Counted once it is on disk: counted before, the wait below could
        # end while the timer's write was still under way, and the file read
        # then held only the first write (seen once on a slow Linux runner).
        out = real(path, obj, **kw)
        writes.append(path)
        return out

    monkeypatch.setattr(fsutil, "atomic_write_json", counted)
    # Room for the first write and the burst inside one turn: at 0.4 s a
    # slow disk's first write (an fsync) left the timer due mid-burst.
    monkeypatch.setattr(st, "SAVE_EVERY_S", 1.5)
    st._LAST_WRITE[0] = float("-inf")
    for i in range(30):
        st.update(
            "api-auth",
            lambda r, i=i: st.note_prompt(r, "token%d refresh" % i, time.time()),
        )
    assert len(writes) == 1  # the first, at once; the rest wait their turn
    until = time.time() + st.SAVE_EVERY_S + 5
    while len(writes) < 2 and time.time() < until:
        time.sleep(0.05)
    assert len(writes) == 2
    on_disk = json.loads(open(st.store_path()).read())
    assert "token29" in json.dumps(on_disk["records"]["api-auth"])
    # A change still waiting is written by a reset (and at exit: flush).
    st.update("api-auth", lambda r: st.note_prompt(r, "lastword here", time.time()))
    st.reset()
    assert len(writes) == 3 and os.path.exists(st.store_path())
    assert "lastword" in json.dumps(st.record("api-auth"))


def test_what_a_person_did_is_written_at_once(monkeypatch):
    """The store writes the words a send or a turn adds at most every
    SAVE_EVERY_S; a crash in those seconds loses only words the index
    derives (the text stays with the session: its own history, Home's
    thread, the queue). What a person did, which nothing can read back — a
    correction, a remembered pick, a rename, a removal — is written at once,
    and takes the waiting change with it."""
    import json

    from backend import fsutil

    writes = []
    real = fsutil.atomic_write_json

    def counted(path, obj, **kw):
        writes.append(path)
        return real(path, obj, **kw)

    monkeypatch.setattr(fsutil, "atomic_write_json", counted)
    monkeypatch.setattr(st, "SAVE_EVERY_S", 60.0)
    st._LAST_WRITE[0] = float("-inf")
    st.update("api-auth", lambda r: st.note_prompt(r, "token refresh", time.time()))
    st.update("api-auth", lambda r: st.note_prompt(r, "rotate keys", time.time()))
    assert len(writes) == 1  # the second waits its turn
    st.learn("rotate the signing keys", away="api-auth", to="billing")
    assert len(writes) == 2  # the correction, at once, with the waiting words
    on_disk = json.loads(open(st.store_path()).read())
    assert any(k.startswith("billing\t") for k in on_disk["signals"])
    assert "rotat" in json.dumps(on_disk["records"]["api-auth"]["words"])
    assert st._PENDING["timer"] is None
    st.rename_session("api-auth", "auth-api")
    assert len(writes) == 3
    assert "auth-api" in json.loads(open(st.store_path()).read())["records"]
    st.on_removed("auth-api", kept=False)
    assert len(writes) == 4


@pytest.mark.parametrize("started", [5.0, 1e6])
def test_the_first_change_is_written_at_once_however_long_the_machine_has_run(
    tmp_path, monkeypatch, started
):
    """The monotonic clock counts from the machine's start: on one started
    seconds ago (a CI runner) the first change was held back like the
    rest, and a stop before the timer lost it."""
    import os
    import types

    monkeypatch.setenv("MINDFLOCK_TOPICS_FILE", str(tmp_path / "topics.json"))
    st.reset()  # as a process starts: nothing loaded, nothing written yet
    base = time.monotonic()
    clock = types.SimpleNamespace(
        **{k: getattr(time, k) for k in dir(time) if not k.startswith("_")}
    )
    clock.monotonic = lambda: started + time.monotonic() - base
    monkeypatch.setattr(st, "time", clock)
    monkeypatch.setattr(st, "SAVE_EVERY_S", 600.0)
    try:
        st.update("api-auth", lambda r: st.note_prompt(r, "token refresh", time.time()))
        assert os.path.exists(st.store_path())
        st.update("api-auth", lambda r: st.note_prompt(r, "rotate keys", time.time()))
        assert st._PENDING["timer"] is not None  # the second waits its turn
    finally:
        st.reset()


_SIGTERM_CHILD = r"""
import os, sys, time, types
sys.path.insert(0, %(root)r)
from backend.web.core import session_topics as st
# A machine started seconds ago, as a CI runner often is: its monotonic
# clock (counted from the start) is under SAVE_EVERY_S.
_base = time.monotonic()
st.time = types.SimpleNamespace(
    **{k: getattr(time, k) for k in dir(time) if not k.startswith("_")}
)
st.time.monotonic = lambda: 5.0 + time.monotonic() - _base
st.SAVE_EVERY_S = 600.0
st.update("api-auth", lambda r: st.note_prompt(r, "token refresh", time.time()))
st.update("api-auth", lambda r: st.note_prompt(r, "quarterlyexport wording", time.time()))
print(
    "ready: first change on disk %%s, second waiting %%s"
    %% (os.path.exists(st.store_path()), st._PENDING["timer"] is not None),
    flush=True,
)

async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        while True:
            m = await receive()
            if m["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif m["type"] == "lifespan.shutdown":
                if %(flush)r:
                    st.flush()  # as backend/web/server.py's lifespan does
                await send({"type": "lifespan.shutdown.complete"})
                return

import uvicorn
# As backend/web/run.py serves: uvicorn's own SIGTERM handling.
uvicorn.Server(uvicorn.Config(app, uds=%(uds)r, log_level="warning")).run()
"""


@pytest.mark.parametrize("lifespan_flush", [True, False])
def test_a_sigterm_to_the_server_writes_the_waiting_change(tmp_path, lifespan_flush):
    """The server (uvicorn, backend/web/run.py) stopped by SIGTERM — a
    restart, an update, the desktop app quitting — writes the change still
    waiting its turn, so a stop loses nothing. Not by atexit alone: uvicorn
    re-raises the SIGTERM once its lifespan is done and the process dies by
    the signal, running no atexit (without the lifespan's flush the change
    is lost: the False case). backend/web/server.py's lifespan flushes."""
    import json
    import os
    import signal
    import subprocess
    import sys
    from pathlib import Path

    root = str(Path(__file__).resolve().parents[2])
    store = tmp_path / "topics.json"
    import shutil
    import tempfile

    # A short folder: a socket path has ~100 characters on macOS.
    short = short_tmp.mkdtemp("mfst")
    uds = os.path.join(short, "s.sock")
    env = dict(os.environ, MINDFLOCK_TOPICS_FILE=str(store))
    p = subprocess.Popen(
        [
            sys.executable,
            "-c",
            _SIGTERM_CHILD % {"root": root, "uds": uds, "flush": lifespan_flush},
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )

    def on_disk() -> str:
        # The api-auth record as written; nothing written reads as nothing.
        if not store.exists():
            return ""
        return json.dumps(json.loads(store.read_text())["records"].get("api-auth"))

    try:
        # The child's own word that the first change is on disk and the
        # second waits, said before it serves: not a guess at its timing.
        ready = p.stdout.readline().decode()
        assert ready.startswith("ready:"), ready + p.stdout.read().decode()
        assert "first change on disk True, second waiting True" in ready, ready
        until = time.time() + 30
        while not os.path.exists(uds) and time.time() < until:
            assert p.poll() is None, p.stdout.read().decode()
            time.sleep(0.05)
        assert os.path.exists(uds), "the child never served"
        # Before the stop only the first change is on disk.
        assert "token" in on_disk() and "quarterlyexport" not in on_disk()
        p.send_signal(signal.SIGTERM)
        out = p.communicate(timeout=30)[0].decode()
    finally:
        if p.poll() is None:
            p.kill()
        shutil.rmtree(short, ignore_errors=True)
    # Ended by the signal uvicorn re-raised: no atexit ran.
    assert p.returncode == -signal.SIGTERM, out
    assert ("quarterlyexport" in on_disk()) is lifespan_flush, out
    if lifespan_flush:
        from backend.web import server

        src = Path(server.__file__).read_text()
        shutdown = src[src.index("async def lifespan(") :]
        shutdown = shutdown[shutdown.index("    finally:") :]
        assert "_session_topics.flush()" in shutdown[:1500]
