"""Rolling backups of state.json and boot-time recovery (core.state_backup).
Everything runs on a tmp state file; the To-do store is redirected."""

from __future__ import annotations

import json
import os

import pytest

from backend.web.core import state_backup as sb

HOUR = 3600.0


@pytest.fixture
def state(tmp_path):
    p = tmp_path / "state.json"
    p.write_text(json.dumps({"instances": [{"title": "a"}]}))
    return p


def test_snapshot_is_hourly_and_keeps_a_ring(state):
    t0 = 1_800_000_000.0
    first = sb.snapshot(state, now=t0)
    assert first is not None and first.read_bytes() == state.read_bytes()
    # Within the hour: no second copy, even if the file changed.
    state.write_text(json.dumps({"instances": [{"title": "b"}]}))
    assert sb.snapshot(state, now=t0 + 60) is None
    for i in range(1, 9):
        state.write_text(json.dumps({"instances": [{"title": "n%d" % i}]}))
        assert sb.snapshot(state, now=t0 + i * HOUR) is not None
    ring = sb.backups(state)
    assert len(ring) == sb.KEEP
    assert json.loads(ring[0].read_text())["instances"][0]["title"] == "n8"


def test_snapshot_skips_an_unchanged_file_and_a_corrupt_one(state):
    t0 = 1_800_000_000.0
    sb.snapshot(state, now=t0)
    assert sb.snapshot(state, now=t0 + 2 * HOUR) is None  # same bytes
    assert len(sb.backups(state)) == 1
    state.write_text("{not json")
    assert sb.snapshot(state, now=t0 + 5 * HOUR) is None
    assert len(sb.backups(state)) == 1


def test_recover_quarantines_and_restores_the_newest_good_backup(state):
    t0 = 1_800_000_000.0
    sb.snapshot(state, now=t0)
    good = state.read_bytes()
    # A newer backup that is itself damaged is skipped.
    bad = sb.backup_dir(state) / (sb.PREFIX + "29991231-000000")
    bad.write_text("garbage")
    state.write_text('{"instances": [')  # truncated write
    n = sb.recover(state, now=t0 + HOUR)
    assert n is not None
    assert state.read_bytes() == good
    q = n["quarantined"]
    assert os.path.basename(q).startswith("state.json.corrupt-")
    assert open(q).read() == '{"instances": ['
    assert sb.notice()["restored_from"].endswith(sb.backups(state)[1].name)


def test_recover_leaves_a_good_or_missing_file_alone(state, tmp_path):
    assert sb.recover(state) is None
    assert sb.recover(tmp_path / "nope.json") is None


def test_recover_without_a_backup_leaves_it_for_loadstate(state):
    state.write_text("{bad")
    assert sb.recover(state) is None
    assert (
        state.read_text() == "{bad"
    )  # LoadState quarantines and starts empty, as before


def test_a_newer_schema_is_not_corruption(state):
    state.write_text(json.dumps({"schema_version": 999, "instances": []}))
    assert sb.recover(state) is None


def test_announce_adds_one_needs_you_todo(state, tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_ASSISTANT_DIR", str(tmp_path / "assistant"))
    sb.snapshot(state, now=1_800_000_000.0)
    state.write_text("{")
    sb.recover(state, now=1_800_003_600.0)
    assert sb.announce() is True
    from backend.web.addons.todo import store

    items = store.list_items()
    hits = [i for i in items if i.get("key", "").startswith("state-restored:")]
    assert len(hits) == 1
    assert hits[0]["kind"] == "needs_you" and hits[0]["priority"] == "high"
    assert "state.json.corrupt-" in hits[0]["details"]
    assert sb.announce() is False  # once


def test_backup_dir_takes_the_config_dirs_bits(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    os.chmod(home, 0o700)
    p = home / "state.json"
    p.write_text("{}")
    sb.snapshot(p, now=1_800_000_000.0)
    assert (sb.backup_dir(p).stat().st_mode & 0o777) == 0o700
