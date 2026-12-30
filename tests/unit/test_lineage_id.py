"""A session's identity across devices and accounts (SPEC §13.1 "Identity",
T-107): ``Instance.LineageId`` and ``Instance.Moved``, how they persist,
reach the row, travel with a move and come out of the merged list."""

from __future__ import annotations

import datetime as _dt
import json
import re

import pytest

from backend import session
from backend.session import instance as I
from backend.session.instance import FromInstanceData, new_instance
from backend.session.storage import InstanceData
from backend.web.core import decisions, remote, snapshot


def _new(title="api-auth", **kw):
    return new_instance(
        session.InstanceOptions(title=title, path="/tmp/x", program="claude", **kw)
    )


def _reload(inst):
    """Instance → InstanceData → state.json bytes → Instance."""
    raw = json.loads(json.dumps(inst.ToInstanceData().to_dict()))
    return FromInstanceData(InstanceData.from_dict(raw), attach=False)


# --------------------------------------------------------------------------- #
# The engine: a new session, a saved one, a moved one
# --------------------------------------------------------------------------- #
def test_a_new_session_gets_its_own_lineage_id():
    a, b = _new("a"), _new("b")
    assert re.fullmatch(r"[0-9a-f]{32}", a.LineageId)
    assert a.LineageId != b.LineageId
    assert a.Moved == {}


def test_a_session_created_to_continue_one_keeps_its_id_and_move():
    inst = _new(
        lineage_id="lin-api-auth",
        moved={"from": "studio-laptop", "reason": "memory", "at": 1798070000.7},
    )
    assert inst.LineageId == "lin-api-auth"
    assert inst.Moved == {"from": "studio-laptop", "reason": "memory", "at": 1798070000}


@pytest.mark.parametrize("bad", ["", " x", "a" * 65, "a/b", "a\nb", None, 7])
def test_a_malformed_lineage_id_is_never_adopted(bad):
    inst = _new(lineage_id=bad)
    assert re.fullmatch(r"[0-9a-f]{32}", inst.LineageId)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "memory",
        {"from": "", "reason": "memory", "at": 1},
        {"from": "mac-mini", "reason": "boredom", "at": 1},
        {"from": "a\nb", "reason": "memory", "at": 1},
        {"from": "mac/mini", "reason": "you", "at": 1},
    ],
)
def test_a_malformed_move_record_is_dropped(bad):
    assert I.clean_moved(bad) == {}


def test_a_bad_time_reads_zero_and_the_keys_keep_their_order():
    got = I.clean_moved({"at": True, "reason": "cpu", "from": "mac-mini", "x": 1})
    assert list(got) == ["from", "reason", "at"] and got["at"] == 0


def test_lineage_and_move_survive_a_save_and_reach_the_row():
    inst = _new(
        lineage_id="lin-api-auth",
        moved={"from": "studio-laptop", "reason": "you", "at": 5},
    )
    d = inst.ToInstanceData().to_dict()
    # Emitted last, after every older key (state.json is a byte contract).
    assert list(d)[-2:] == ["lineage_id", "moved"]
    back = _reload(inst)
    assert back.LineageId == "lin-api-auth"
    assert back.Moved == {"from": "studio-laptop", "reason": "you", "at": 5}
    row = snapshot._instance_json(back, cheap=True)
    assert row["lineage_id"] == "lin-api-auth"
    assert row["moved"] == {"from": "studio-laptop", "reason": "you", "at": 5}


def test_a_session_that_never_moved_has_no_move_key_and_a_null_row_field():
    inst = _new()
    assert "moved" not in inst.ToInstanceData().to_dict()
    assert snapshot._instance_json(_reload(inst), cheap=True)["moved"] is None


def test_a_session_saved_before_lineage_ids_gets_a_stable_one():
    when = _dt.datetime(2026, 12, 1, 9, 30, tzinfo=_dt.timezone.utc)
    old = InstanceData(title="legacy", program="claude", created_at=when)
    assert "lineage_id" not in old.to_dict()  # an old entry, as it was
    one = FromInstanceData(InstanceData.from_dict(old.to_dict()), attach=False)
    two = FromInstanceData(InstanceData.from_dict(old.to_dict()), attach=False)
    assert one.LineageId and one.LineageId == two.LineageId
    other = FromInstanceData(
        InstanceData(title="legacy-2", program="claude", created_at=when),
        attach=False,
    )
    assert other.LineageId != one.LineageId
    # Written down at its next save, so a rename keeps it.
    saved = one.ToInstanceData().to_dict()
    assert saved["lineage_id"] == one.LineageId
    one.Title = "renamed"
    assert _reload(one).LineageId == saved["lineage_id"]


def test_a_rename_keeps_the_lineage_id():
    inst = _new("before")
    lid = inst.LineageId
    inst.Title = "after"
    assert _reload(inst).LineageId == lid


# --------------------------------------------------------------------------- #
# The move: why, and what a handoff create carries
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "reason, auto, kind, want",
    [
        ("", False, "", "you"),
        ("moved by hand", False, "", "you"),
        ("moved back (undo)", False, "", "back"),
        ("moved back (undo)", True, "", "back"),
        ("this machine is short of memory", True, "", "memory"),
        ("CPU is busy here", True, "", "cpu"),
        ("this machine is overloaded; mac-mini has room", True, "", "short"),
        ("anything", True, "cpu", "cpu"),
        ("anything", False, "nonsense", "you"),
    ],
)
def test_move_kind(reason, auto, kind, want):
    assert remote.move_kind(reason, auto, kind) == want
    assert want in I.MOVE_REASONS


HANDOFF = {"id": "abc123def456", "transfer": "", "file": "handoff.patch", "tree": "t"}


def test_a_handoff_over_the_link_keeps_its_identity():
    lid, moved = remote.carried_identity(
        {"handoff": HANDOFF, "lineage_id": "lin-api-auth"},
        {"device": "studio-laptop", "verified": True, "reason": "x", "kind": "memory"},
        now=100.0,
    )
    assert lid == "lin-api-auth"
    assert moved == {"from": "studio-laptop", "reason": "memory", "at": 100}


@pytest.mark.parametrize(
    "payload, placed",
    [
        ({"lineage_id": "lin-x"}, {"device": "studio-laptop"}),  # not a handoff
        ({"handoff": HANDOFF, "lineage_id": "lin-x"}, None),  # not over the link
        ({"handoff": HANDOFF, "lineage_id": "lin-x"}, {"device": ""}),
    ],
)
def test_any_other_create_is_a_new_session(payload, placed):
    assert remote.carried_identity(payload, placed) == ("", {})


def test_a_handoff_with_a_bad_lineage_id_still_records_the_move():
    lid, moved = remote.carried_identity(
        {"handoff": HANDOFF, "lineage_id": "no good"},
        {"device": "studio-laptop", "reason": "moved by hand"},
        now=1.0,
    )
    assert lid == "" and moved["reason"] == "you"


# --------------------------------------------------------------------------- #
# The merged list: the label, the copy a move is still making, follow()
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "reason, want",
    [
        ("memory", "on mac-mini · moved for memory"),
        ("cpu", "on mac-mini · moved for CPU"),
        ("short", "on mac-mini · moved to free studio-laptop"),
        ("you", "on mac-mini · moved by you"),
        ("back", "on mac-mini · brought back"),
        ("boredom", ""),
    ],
)
def test_moved_label(reason, want):
    moved = {"from": "studio-laptop", "reason": reason, "at": 0}
    assert remote.moved_label(moved, "mac-mini") == want


def test_moved_label_with_nothing_to_say():
    assert remote.moved_label(None, "mac-mini") == ""


def _device(rows):
    return {
        "key": "mac-mini",
        "host": "mac-mini",
        "reachable": True,
        "remote_control": True,
        "auth": False,
        "last_seen": 0.0,
        "instances": rows,
        "instances_ok": True,
        "error": "",
    }


@pytest.fixture()
def devices(monkeypatch):
    monkeypatch.setattr(remote, "_DEVICES", {})
    monkeypatch.setattr(remote, "_SELF", {})
    return remote._DEVICES


def test_a_moved_row_on_the_merged_list_says_where_and_why(devices):
    moved = {"from": "studio-laptop", "reason": "memory", "at": 1}
    devices["mac-mini"] = _device(
        [{"title": "docs-search", "lineage_id": "lin-d", "moved": dict(moved)}]
    )
    (row,) = remote.merged_instances()
    assert row["title"] == "mac-mini::docs-search"
    assert row["lineage_id"] == "lin-d"  # never namespaced
    assert row["moved"] == dict(moved, label="on mac-mini · moved for memory")
    # The device's own snapshot is not touched.
    assert "label" not in devices["mac-mini"]["instances"][0]["moved"]


def test_the_copy_a_move_is_making_is_left_out_while_the_original_runs_here():
    here = [_new(lineage_id="lin-a")]
    copy = {
        "title": "mac-mini::a",
        "lineage_id": "lin-a",
        "handoff": {"receiving": True},
    }
    other = {
        "title": "mac-mini::b",
        "lineage_id": "lin-b",
        "handoff": {"receiving": True},
    }
    done = {"title": "mac-mini::c", "lineage_id": "lin-a", "handoff": None}
    got = remote.without_arriving_copies([copy, other, done], here)
    # The arriving copy of a session that runs here goes; an arriving copy
    # of something else stays; a settled row with the same id stays too (two
    # live sessions: the person should see both).
    assert got == [other, done]
    # Once the original is gone here, the copy shows.
    assert remote.without_arriving_copies([copy], []) == [copy]
    # Rows work as ``here`` too.
    assert remote.without_arriving_copies([copy], [{"lineage_id": "lin-a"}]) == []


def test_follow_finds_where_a_session_lives_now():
    orig = {"title": "a", "lineage_id": "lin-a"}
    copy = {
        "title": "mac-mini::a",
        "lineage_id": "lin-a",
        "handoff": {"receiving": True},
    }
    assert remote.follow("lin-a", [copy, orig]) is orig
    assert remote.follow("lin-a", [copy]) is copy
    assert remote.follow("lin-z", [orig]) is None
    assert remote.follow("", [orig]) is None


# --------------------------------------------------------------------------- #
# Needs you: a card follows the session
# --------------------------------------------------------------------------- #
def test_a_needs_you_card_carries_the_sessions_lineage_id():
    rows = {
        "lead": {"title": "lead", "lineage_id": "lin-lead"},
        "w1": {"title": "w1", "parent": "lead", "lineage_id": "lin-w1"},
    }
    got = decisions._session("w1", rows)
    assert got["lineage_id"] == "lin-w1"  # its own, not its lead's
    assert got["lead"] == "lead"
    # A session with no row (gone) falls back to its title.
    assert decisions._session("gone", rows)["lineage_id"] == "gone"
