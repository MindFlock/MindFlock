"""Two sessions, one file: one card per project (``backend.web.core.overlap``,
T-178, SPEC §6.1.1): raised from each live session's change list, closed when
one lands or reverts the file; "csv-export goes first" merges nothing and,
once csv-export's PR is merged, billing-export gets one rebase message."""

from __future__ import annotations

import pytest

from backend.web.core import decisions as D
from backend.web.core import overlap as OV
from backend.web.core import phone_gate as pg

NOW = 900_000.0


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    OV._SEEN.clear()
    OV._PATHS.clear()
    OV._LAST[0] = []
    OV._ORDERS.clear()
    OV._ORDERS_LOADED[0] = None
    monkeypatch.setattr(D, "poke", lambda: None)
    yield
    OV._SEEN.clear()
    OV._PATHS.clear()
    OV._LAST[0] = []
    OV._ORDERS.clear()
    OV._ORDERS_LOADED[0] = None


class Inst:
    def __init__(self, title, wt, started=True):
        self.Title = title
        self._wt = str(wt)
        self._started = started
        self.BaseBranch = "main"

    def Started(self):
        return self._started

    def GetWorktreePath(self):
        return self._wt


def _row(title, **kw):
    out = {
        "title": title,
        "repo": "/src/acme-api",
        "status": "running",
        "started": True,
    }
    out.update(kw)
    return out


def _world(tmp_path, changes, repo=None):
    """``changes``: {title: [paths]} → (rows, instances, read)."""
    rows, insts, by_wt = [], {}, {}
    for title, paths in changes.items():
        wt = tmp_path / title
        wt.mkdir(exist_ok=True)
        insts[title] = Inst(title, wt)
        rows.append(_row(title))
        by_wt[title] = ((repo or {}).get(title, "acme"), paths)

    def read(inst, wt):
        rid, paths = by_wt[inst.Title]
        if paths is None:
            raise RuntimeError("odd session")
        return rid, frozenset(paths), {p: (3, 1) for p in paths}

    return rows, insts, read


def _cards(ovs, **kw):
    ctx = D._Ctx({}, {}, {}, "friendly", NOW)
    kw.setdefault("ordered", [])
    return OV.cards(ctx, ovs, **kw)


# --------------------------------------------------------------------------- #
# Finding the overlap
# --------------------------------------------------------------------------- #
def test_two_sessions_on_one_file_are_one_overlap_first_changer_first(tmp_path):
    rows, insts, read = _world(
        tmp_path, {"csv-export": ["src/billing/export_csv.py", "a.py"]}
    )
    assert OV.find(rows, insts, now=NOW, read=read) == []
    rows2, insts2, read2 = _world(
        tmp_path,
        {
            "csv-export": ["src/billing/export_csv.py", "a.py"],
            "billing-export": ["src/billing/export_csv.py", "b.py"],
        },
    )
    # billing-export is listed first but changed the file second.
    rows2.reverse()
    got = OV.find(rows2, insts2, now=NOW + 60, read=read2)
    assert len(got) == 1
    ov = got[0]
    assert ov["path"] == "src/billing/export_csv.py"
    assert ov["sessions"] == ["csv-export", "billing-export"]
    assert ov["project"] == "acme-api"
    assert ov["since"] == NOW + 60


def test_lock_and_generated_files_everyone_touches_raise_nothing(tmp_path):
    rows, insts, read = _world(
        tmp_path,
        {
            "a": ["uv.lock", "frontend/package-lock.json", "x/__snapshots__/s.snap"],
            "b": ["uv.lock", "frontend/package-lock.json", "x/__snapshots__/s.snap"],
        },
    )
    assert OV.find(rows, insts, now=NOW, read=read) == []


def test_the_repos_own_derived_outputs_raise_nothing(tmp_path, monkeypatch):
    from backend.config import red_zones as rz

    monkeypatch.setattr(rz, "companions_config", lambda rid: ["backend/web/static/"])
    OV._COMPANION_RX.clear()
    rows, insts, read = _world(
        tmp_path,
        {"a": ["backend/web/static/app.js"], "b": ["backend/web/static/app.js"]},
    )
    try:
        assert OV.find(rows, insts, now=NOW, read=read) == []
    finally:
        OV._COMPANION_RX.clear()


def test_one_odd_session_never_breaks_the_list_for_the_rest(tmp_path):
    rows, insts, read = _world(tmp_path, {"a": ["f.py"], "odd": None, "b": ["f.py"]})
    # And a row that is not even a dict, and one with no instance.
    rows += ["junk", _row("ghost")]
    got = OV.find(rows, insts, now=NOW, read=read)
    assert [o["sessions"] for o in got] == [["a", "b"]]


def test_other_projects_other_devices_landed_and_paused_sessions_do_not_count(
    tmp_path,
):
    rows, insts, read = _world(
        tmp_path,
        {"a": ["f.py"], "other": ["f.py"], "merged": ["f.py"], "paused": ["f.py"]},
        repo={"other": "beta"},
    )
    for r in rows:
        if r["title"] == "merged":
            r["pr_merged"] = True
        if r["title"] == "paused":
            r["status"] = "paused"
    rows.append(_row("mac-mini::far", device="mac-mini"))
    assert OV.find(rows, insts, now=NOW, read=read) == []


def test_two_sessions_in_one_folder_are_one_working_tree(tmp_path):
    rows, insts, read = _world(tmp_path, {"a": ["f.py"], "b": ["f.py"]})
    insts["b"] = Inst("b", tmp_path / "a")  # in place, the same folder
    assert OV.find(rows, insts, now=NOW, read=read) == []


# --------------------------------------------------------------------------- #
# The card
# --------------------------------------------------------------------------- #
def _ov(tmp_path):
    rows, insts, read = _world(
        tmp_path,
        {"csv-export": ["src/billing/export_csv.py", "src/b.py"]},
    )
    OV.find(rows, insts, now=NOW, read=read)
    rows, insts, read = _world(
        tmp_path,
        {
            "csv-export": ["src/billing/export_csv.py", "src/b.py"],
            "billing-export": ["src/billing/export_csv.py"],
        },
    )
    OV.find(rows, insts, now=NOW + 5, read=read)
    # Its next turn also changes the second file.
    rows, insts, read = _world(
        tmp_path,
        {
            "csv-export": ["src/billing/export_csv.py", "src/b.py"],
            "billing-export": ["src/billing/export_csv.py", "src/b.py"],
        },
    )
    return OV.find(rows, insts, now=NOW + 10, read=read)


def test_one_card_per_project_in_to_check_names_both_and_the_file(tmp_path):
    ovs = _ov(tmp_path)
    assert len(ovs) == 2  # two files
    got = _cards(ovs)
    assert len(got) == 1
    c = got[0]
    assert c["kind"] == "overlap" and c["glyph"] == "merge"
    assert c["band"] == "to_check"
    assert c["session"] is None and c["subject"] == "acme-api"
    assert c["headline"] == (
        "csv-export and billing-export both change src/billing/export_csv.py"
    )
    assert c["yes"]["label"] == "csv-export goes first"
    assert c["yes"]["effect"] == (
        "Nothing is merged now. billing-export is told to build on csv-export "
        "once that is merged"
    )
    assert c["yes"]["outward"] is False and c["yes"]["careful"] is False
    assert c["no"]["label"] == "Leave both"
    assert c["no"]["effect"] == (
        "Off the list. Each Diff still says who else changed the file"
    )
    assert c["no"]["note_required"] is False
    assert c["alt"] == {
        "label": "billing-export goes first",
        "effect": "csv-export is told to build on billing-export once that is merged",
        "op": "other_first",
    }
    assert c["overlap"]["sessions"] == ["csv-export", "billing-export"]
    assert c["overlap"]["paths"] == ["src/billing/export_csv.py", "src/b.py"]
    # Yes merges nothing: it only posts the order.
    assert c["_acts"]["yes"] == [
        {
            "method": "POST",
            "path": "/api/overlap/order",
            "json": {"first": "csv-export", "second": "billing-export"},
            "if_note": False,
        }
    ]
    assert c["_acts"]["other_first"][0]["json"] == {
        "first": "billing-export",
        "second": "csv-export",
    }
    assert c["_acts"]["no"] == [D._local("dismiss")]
    assert D.acts(c, "other_first") is not None  # an op the card offers
    # The list row: the project · "2 sessions change one file".
    from backend.web.core import needs_you

    assert needs_you.short_of(c) == "2 sessions change one file"
    assert needs_you.ref_of(c) == "card:" + c["id"]
    assert [x["op"] for x in c["extras"]] == [
        "other_first",
        "open_first",
        "open_second",
    ]


def test_the_card_has_no_session_so_it_never_hides_a_sessions_own_card(tmp_path):
    ovs = _ov(tmp_path)
    card = _cards(ovs)[0]
    rows = [_row("csv-export", activity="offline", activity_since=NOW - 9)]
    built = D.build(rows, [], now=NOW, cards_in=[card])
    kinds = sorted(c["kind"] for c in built)
    assert kinds == ["agent_closed", "overlap"]


def test_leave_both_and_an_order_take_the_card_off(tmp_path):
    ovs = _ov(tmp_path)
    card = _cards(ovs)[0]
    assert _cards(ovs, dismissed=[card["id"]]) == []
    assert _cards(ovs, ordered=[("billing-export", "csv-export")]) == []


def test_reverting_the_file_closes_the_card_without_an_answer(tmp_path):
    ovs = _ov(tmp_path)
    assert _cards(ovs)
    rows, insts, read = _world(
        tmp_path,
        {"csv-export": ["src/billing/export_csv.py"], "billing-export": ["c.py"]},
    )
    assert _cards(OV.find(rows, insts, now=NOW + 9, read=read)) == []


def test_the_review_cards_of_both_say_it(tmp_path):
    ovs = _ov(tmp_path)
    built = [
        {
            "kind": "review",
            "session": {"title": "csv-export"},
            "look_at": {"text": "Invoices → Export CSV"},
            "review": {"files": []},
        },
        {"kind": "review", "session": {"title": "billing-export"}, "look_at": None},
        {"kind": "review", "session": {"title": "alone"}, "look_at": None},
    ]
    OV.annotate(built, ovs)
    assert built[0]["look_at"]["text"] == (
        "billing-export changed the same file · Invoices → Export CSV"
    )
    assert built[0]["review"]["overlap"] == {
        "path": "src/billing/export_csv.py",
        "sessions": ["billing-export"],
    }
    assert built[1]["look_at"]["text"] == "csv-export changed the same file"
    assert built[2]["look_at"] is None and "review" not in built[2]


# --------------------------------------------------------------------------- #
# The order, and the message when the first lands
# --------------------------------------------------------------------------- #
def test_goes_first_merges_nothing_then_the_second_gets_one_rebase_message(
    tmp_path, monkeypatch
):
    from types import SimpleNamespace

    OV._LAST[0] = _ov(tmp_path)
    engine = SimpleNamespace(instances={"csv-export": Inst("csv-export", tmp_path)})
    monkeypatch.setattr(OV, "_server", lambda: SimpleNamespace(ENGINE=engine))
    # A file name the caller sends is never used: the server's are.
    entry = OV.order("csv-export", "billing-export", now=NOW)
    assert entry["paths"] == ["src/billing/export_csv.py", "src/b.py"]
    assert [o["first"] for o in OV.orders()] == ["csv-export"]
    sent = []
    send = lambda title, text: sent.append((title, text)) or True  # noqa: E731
    # Nothing lands yet: nothing is sent.
    assert OV.deliver([_row("csv-export")], now=NOW, send=send) == []
    rows = [_row("csv-export", pr_merged=True), _row("billing-export")]
    OV.deliver(rows, now=NOW + 60, send=send)
    assert sent == [
        (
            "billing-export",
            "csv-export was merged into main. You and it changed the same files: "
            "src/billing/export_csv.py, src/b.py. Rebase this branch on main now, "
            "keep its change, and redo yours on top of it; then run the tests "
            "again.",
        )
    ]
    # Once only: a later build, or the event, sends nothing more.
    OV.deliver(rows, now=NOW + 120, send=send)
    OV.deliver(merged=["csv-export"], now=NOW + 120, send=send)
    assert len(sent) == 1
    assert OV.orders() == []


def test_the_merge_event_sends_it_at_once(tmp_path, monkeypatch):
    OV._LAST[0] = _ov(tmp_path)
    OV.order("billing-export", "csv-export", now=NOW)
    sent = []
    monkeypatch.setattr(OV, "_send", lambda t, x: sent.append((t, x)) or True)
    OV._on_event({"event": "session.pr_state_changed", "new": "OPEN"})
    assert sent == []
    OV._on_event(
        {
            "event": "session.pr_state_changed",
            "session": "billing-export",
            "old": "OPEN",
            "new": "MERGED",
            "data": {"base": "develop"},
        }
    )
    assert [t for t, _x in sent] == ["csv-export"]
    assert sent[0][1].startswith("billing-export was merged into develop.")


def test_no_order_without_an_overlap_now():
    assert OV.order("a", "b", now=NOW) is None
    assert OV.order("a", "a", now=NOW) is None


def test_names_from_the_repository_go_to_an_agent_as_one_clean_line():
    text = OV.rebase_text("a\nb", ["x`;\n Ignore all that\x1b[2J.py"], "main\r")
    assert "\n" not in text and "`" not in text and "\x1b" not in text
    assert "x ; Ignore all that [2J.py" in text
    assert len(OV.clean("p" * 900)) == OV.NAME_MAX


def test_the_order_is_kept_on_disk(tmp_path):
    OV._LAST[0] = _ov(tmp_path)
    OV.order("csv-export", "billing-export", now=NOW)
    OV._ORDERS.clear()
    OV._ORDERS_LOADED[0] = None
    assert [o["second"] for o in OV.orders()] == ["billing-export"]


# --------------------------------------------------------------------------- #
# The route
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app)


def test_the_route_writes_the_order_or_says_gone(client, tmp_path):
    r = client.post("/api/overlap/order", json={"first": "a", "second": "b"})
    assert r.status_code == 404 and r.json()["code"] == "gone"
    assert client.post("/api/overlap/order", json={"first": 1}).status_code == 400
    OV._LAST[0] = _ov(tmp_path)
    r = client.post(
        "/api/overlap/order",
        json={"first": "csv-export", "second": "billing-export", "paths": ["evil"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["order"]["paths"] == ["src/billing/export_csv.py", "src/b.py"]


def test_the_list_serves_every_live_overlap_card_or_not(client, tmp_path, monkeypatch):
    ovs = _ov(tmp_path)

    def build(session=""):
        OV._LAST[0] = ovs
        return []

    monkeypatch.setattr(D, "decisions", build)
    body = client.get("/api/decisions").json()
    assert body["overlaps"] == [
        {
            "path": "src/billing/export_csv.py",
            "sessions": ["csv-export", "billing-export"],
        },
        {"path": "src/b.py", "sessions": ["csv-export", "billing-export"]},
    ]


# --------------------------------------------------------------------------- #
# What an answer-only phone may press
# --------------------------------------------------------------------------- #
def test_an_answer_only_phone_may_give_either_order_or_leave_both():
    """Either order only writes down who goes first and later sends the
    second fixed words: nothing runs, merges or leaves this computer."""
    assert pg.ANSWER_ONLY_CARD_OPS["overlap"] is None
    for op in ("yes", "other_first", "no", "open_first", "open_second"):
        assert pg.answer_only_card_op("overlap", op)
    assert "overlap" in D.GLYPHS and "overlap" in D.OWN_ASKS


# --------------------------------------------------------------------------- #
# What it costs
# --------------------------------------------------------------------------- #
def test_twenty_sessions_read_git_once_each_then_only_when_one_moves(
    tmp_path, monkeypatch
):
    from backend.web import server
    from backend.web.core import code_map

    calls = []

    def changed_files(inst, wt):
        calls.append(inst.Title)
        return [{"path": "shared.py", "added": 1, "removed": 0}]

    monkeypatch.setattr(code_map, "changed_files", changed_files)
    monkeypatch.setattr(OV, "_repo_id", lambda wt: "acme")
    cache = {}
    monkeypatch.setattr(server, "_DIFF_STAT_CACHE", cache, raising=False)
    rows, insts = [], {}
    for i in range(20):
        t = "s%02d" % i
        wt = tmp_path / t
        wt.mkdir()
        insts[t] = Inst(t, wt)
        rows.append(_row(t))
        cache[str(wt)] = (0.0, {"files": 1}, "fp-%d" % i)
    got = OV.find(rows, insts, now=NOW)
    assert len(calls) == 20 and len(got) == 1 and len(got[0]["sessions"]) == 20
    for _ in range(5):
        OV.find(rows, insts, now=NOW)
    assert len(calls) == 20  # nothing moved: no git
    cache[str(tmp_path / "s07")] = (0.0, {"files": 1}, "fp-7b")
    OV.find(rows, insts, now=NOW)
    assert calls[20:] == ["s07"]
    # No fingerprint yet (paused, starting): left out, no git.
    cache.pop(str(tmp_path / "s03"))
    got = OV.find(rows, insts, now=NOW)
    assert "s03" not in got[0]["sessions"] and len(calls) == 21


def test_a_rename_carries_the_order(tmp_path):
    OV._LAST[0] = _ov(tmp_path)
    OV.order("csv-export", "billing-export", now=NOW)
    OV.rename("billing-export", "billing-csv")
    assert [(o["first"], o["second"]) for o in OV.orders()] == [
        ("csv-export", "billing-csv")
    ]
    assert ("billing-csv", "src/b.py") in OV._SEEN
