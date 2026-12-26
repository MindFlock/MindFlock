"""The paired phones' push store (``backend/web/core/push_pairs.py``).

One record per phone, keyed by the computer's phone id; mode 0600, atomic,
read-modify-write under a lock that holds between processes; nothing secret
in a repr or a log; a damaged file never breaks anything. Temporary folders
only.
"""

from __future__ import annotations

import json
import multiprocessing
import os
import stat

import pytest

from backend.web.core import push_e2e as pe
from backend.web.core import push_pairs as pp


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.delenv("MINDFLOCK_PHONE_PUSH_FILE", raising=False)
    monkeypatch.setattr(pp, "_CACHE", {"path": None, "sig": None, "phones": {}})
    return tmp_path / "phone_push.json"


@pytest.fixture
def hooks(monkeypatch):
    calls = {"unregister": [], "word": []}
    monkeypatch.setattr(
        pp, "on_unregister", lambda rec: calls["unregister"].append(rec)
    )
    monkeypatch.setattr(pp, "on_word", lambda pid: calls["word"].append(pid))
    return calls


def _keys():
    secret, uid = os.urandom(32), os.urandom(16)
    ppriv = pe.new_private()
    request = {
        "phone_uid": uid.hex(),
        "push_public_key": pe.public_bytes(ppriv).hex(),
        "push_key_proof": pe.phone_key_proof(secret, pe.public_bytes(ppriv), uid).hex(),
        "push_contract": 3,
    }
    got = pe.computer_pair(secret, request)
    assert got.outcome == pe.PUSH
    return got


def _add(pid="p1", uid=None, now=100.0):
    got = _keys()
    rec, replaced = pp.add(
        pid, phone_uid=uid or got.phone_uid, private=got.private, keys=got.keys, now=now
    )
    return got, rec, replaced


def test_it_lives_beside_phones_json_with_mode_0600(store):
    assert pp.path() == str(store)
    _add()
    assert stat.S_IMODE(os.stat(store).st_mode) == 0o600
    doc = json.loads(store.read_text())
    assert set(doc) == {"v", "phones"} and set(doc["phones"]) == {"p1"}


def test_a_store_that_cannot_be_read_now_is_never_overwritten(store, monkeypatch):
    _add("p1")
    before = open(pp.path(), "rb").read()
    real = open

    def busy(p, *a, **kw):
        if str(p) == str(pp.path()):
            raise OSError(24, "Too many open files")
        return real(p, *a, **kw)

    monkeypatch.setattr("builtins.open", busy)
    with pytest.raises(OSError):
        _add("p2")
    monkeypatch.undo()
    assert real(str(store), "rb").read() == before


def test_an_env_path_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONE_PUSH_FILE", str(tmp_path / "x" / "push.json"))
    _add()
    assert (tmp_path / "x" / "push.json").exists()


def test_add_records_a_pairing_that_needs_proving_at_once():
    got, rec, replaced = _add(now=123.0)
    assert replaced == []
    assert rec.push and rec.unproven and rec.tried_at is None and not rec.gone
    assert rec.heard_at == 123.0 and rec.created == 123.0
    assert rec.keys() == got.keys
    assert rec.computer_public() == pe.public_bytes(got.private)
    assert rec.phone_uid == got.phone_uid.hex()
    again = pp.get("p1")
    assert again == rec and again is not rec
    assert set(pp.all()) == {"p1"}


def test_the_record_round_trips_every_field():
    _add()
    pp.update(
        "p1",
        lambda r: setattr(r, "activities", {"ab" * 16: 4})
        or setattr(r, "gone", True)
        or setattr(r, "retry_in", 600.0)
        or setattr(r, "tried_at", 5.0),
    )
    pp._CACHE.update(sig=None)  # read the file again
    rec = pp.get("p1")
    assert (rec.activities, rec.gone, rec.retry_in, rec.tried_at) == (
        {"ab" * 16: 4},
        True,
        600.0,
        5.0,
    )


def test_the_cards_and_follows_round_trip_and_bad_entries_are_dropped(store):
    _add()

    def fill(r):
        r.cards = {"permission-1": "permission-1.0a0b0c0d", "bad id!": "x"}
        r.asks = {"permission-1": "ab" * 8, "permission-9": "cd" * 8}
        r.clears = {"review-3.01020304": 2, "review-4.01020304": True}
        r.left = {"review-3.01020304": [5.0, 6.0], "bad id!": [1.0], "x": "no"}
        r.off_at, r.on_at, r.off_from = 10.0, 20.0, 5.0
        r.windows = [[1.0, 2.0], [3.0, "x"], [5.0, 4.0], [6.0, 7.0]]
        r.follows = {
            "ab" * 16: {"session": "api", "shown": "", "at": "1800000000"},
            "cd" * 16: {"session": "web", "shown": "", "at": "5", "end": "1"},
            "ef" * 16: {"session": "x", "shown": "", "at": "soon"},
        }

    pp.update("p1", fill)
    pp._CACHE.update(sig=None)
    rec = pp.get("p1")
    assert rec.cards == {"permission-1": "permission-1.0a0b0c0d"}
    assert rec.asks == {"permission-1": "ab" * 8}  # only for a pushed card
    assert rec.clears == {"review-3.01020304": 2}
    assert rec.left == {"review-3.01020304": [5.0, 6.0]}
    assert (rec.off_at, rec.on_at, rec.off_from) == (10.0, 20.0, 5.0)
    assert rec.windows == [[1.0, 2.0], [6.0, 7.0]]
    assert rec.backlog(1.5) and rec.backlog(2.0) and not rec.backlog(1.0)
    assert not rec.backlog(None) and not rec.backlog(True)
    assert rec.follows == {
        "ab" * 16: {"session": "api", "shown": "", "at": "1800000000"},
        "cd" * 16: {"session": "web", "shown": "", "at": "5", "end": "1"},
    }
    rec.drop_keys()
    assert (rec.cards, rec.asks, rec.clears, rec.left, rec.windows) == (
        {},
        {},
        {},
        {},
        [],
    )
    assert (rec.off_at, rec.on_at, rec.off_from) == (None, None, None)


def test_update_returns_none_without_calling_fn_for_an_unknown_phone():
    called = []
    assert pp.update("nope", lambda r: called.append(r)) is None
    assert called == []


def test_get_returns_a_copy_that_changes_nothing():
    _add()
    rec = pp.get("p1")
    rec.gone = True
    rec.activities["cd" * 16] = 1
    assert pp.get("p1").gone is False and pp.get("p1").activities == {}


def test_a_new_pairing_with_the_same_uid_replaces_the_old_and_hooks_it_once(hooks):
    old_got, old, _ = _add("old")
    _add("other")
    _new_got, new, replaced = _add("new", uid=old_got.phone_uid)
    assert [r.phone_id for r in replaced] == ["old"]
    assert set(pp.all()) == {"other", "new"}
    assert len(hooks["unregister"]) == 1
    told = hooks["unregister"][0]
    assert told.phone_id == "old" and told.sender_token == old.sender_token


def test_delete_hooks_a_record_with_keys_once_then_forgets_it(hooks):
    _got, rec, _ = _add()
    gone = pp.delete("p1")
    assert gone.sender_token == rec.sender_token
    assert pp.get("p1") is None
    assert [r.sender_token for r in hooks["unregister"]] == [rec.sender_token]
    assert pp.delete("p1") is None
    assert len(hooks["unregister"]) == 1


def test_delete_of_a_keyless_record_calls_no_hook(hooks):
    pp.note_version("p1")
    assert pp.get("p1").version_message is True and not pp.get("p1").push
    pp.delete("p1")
    assert hooks["unregister"] == [] and pp.get("p1") is None


def test_a_hook_that_raises_still_lets_the_record_go(monkeypatch):
    def boom(rec):
        raise RuntimeError(rec.sender_token)

    monkeypatch.setattr(pp, "on_unregister", boom)
    _add()
    pp.delete("p1")
    assert pp.get("p1") is None


def test_the_word_ends_a_hold_and_false_makes_a_clear_due_at_once():
    _add(now=10.0)
    pp.update(
        "p1",
        lambda r: setattr(r, "gone", True)
        or setattr(r, "unproven", False)
        or setattr(r, "tried_at", 50.0)
        or setattr(r, "retry_in", 82800.0),
    )
    rec = pp.registered("p1", True, now=60.0)
    assert (rec.gone, rec.heard_at, rec.unproven, rec.tried_at) == (
        False,
        60.0,
        False,
        50.0,
    )
    rec = pp.registered("p1", False, now=70.0)
    assert (rec.gone, rec.heard_at, rec.unproven, rec.tried_at) == (
        False,
        70.0,
        True,
        None,
    )
    assert pp.registered("nobody", True) is None
    pp.note_version("keyless")
    assert pp.registered("keyless", False) is None


def test_no_push_drops_keys_and_version_keeps_the_flag(hooks):
    _add("a")
    _add("b")
    pp.no_push("a", "no_key")
    assert pp.get("a") is None
    pp.no_push("b", "version")
    rec = pp.get("b")
    assert rec.version_message and not rec.push and rec.sender_token == ""
    assert hooks["unregister"] == []  # the phone never registered
    pp.no_push("c", "version")  # also when there were no keys
    assert pp.get("c").version_message


def test_repr_and_str_hold_no_key_token_or_uid():
    got, rec, _ = _add()
    for text in (repr(rec), str(rec), repr(pp.all()), repr(pp.get("p1"))):
        assert rec.sender_token not in text
        assert rec.aead_key.hex() not in text and rec.private_key.hex() not in text
        assert rec.phone_uid not in text
        assert "p1" in text


def test_nothing_secret_is_logged_and_settings_json_is_untouched(
    store, monkeypatch, tmp_path
):
    lines = []

    class Spy:
        def Printf(self, fmt, *a):  # noqa: N802
            lines.append(
                fmt % tuple(a)
                if "%v" not in fmt
                else fmt.replace("%v", "{}").format(*a)
            )

    from backend import log

    monkeypatch.setattr(log, "ErrorLog", Spy())
    _got, rec, _ = _add()
    store.write_text(store.read_text()[:-5])  # damage it
    assert pp.get("p1") is None
    assert lines and "damaged" in lines[-1]
    assert all(
        rec.sender_token not in line and rec.phone_uid not in line for line in lines
    )
    assert not (tmp_path / "settings.json").exists()


@pytest.mark.parametrize(
    "content",
    [b"{not json", b"[]", b'{"phones": []}', b"\xff\xfe", b""],
)
def test_a_damaged_file_reads_as_no_push(store, content):
    store.write_bytes(content)
    assert pp.get("x") is None and pp.all() == {}
    # and the next pairing still works, writing a good file
    _add()
    assert pp.get("p1").push


def test_a_damaged_record_keeps_its_phone_without_push(store):
    _add("good")
    _add("bad")
    doc = json.loads(store.read_text())
    doc["phones"]["bad"]["aead_key"] = "zz"
    doc["phones"]["worse"] = "nope"
    store.write_text(json.dumps(doc))
    pp._CACHE.update(sig=None)
    assert pp.get("good").push
    bad = pp.get("bad")
    assert bad is not None and not bad.push and bad.sender_token == ""
    assert pp.get("worse") is None


def test_switch_on_is_off_with_no_relay_and_reads_no_file(monkeypatch):
    def no_file(*a, **k):
        raise AssertionError("the switch read the store")

    monkeypatch.setattr(pp, "path", no_file)
    monkeypatch.setattr(pp, "_read", no_file)
    assert pp.relay_address() == "" and pp.switch_on() is False
    assert pp.header_value() == "off"
    monkeypatch.setattr(pp, "switch_on", lambda: True)
    assert pp.header_value() == "on"

    def broken():
        raise RuntimeError("x")

    monkeypatch.setattr(pp, "switch_on", broken)
    assert pp.header_value() is None  # no header: "no news", never "off"


def _bump(path_, pid, start, n):
    os.environ["MINDFLOCK_PHONE_PUSH_FILE"] = path_
    pp._CACHE.update(path=None, sig=None, phones={})
    for i in range(n):
        aid = "%02x" % start + "%030x" % i
        pp.update(pid, lambda r, a=aid: r.activities.__setitem__(a, i))


def test_the_lock_holds_between_processes(store, monkeypatch):
    """Two processes each add 25 Live Activity ids to one record: none is
    lost, which needs the inter-process lock around read-modify-write."""
    monkeypatch.setenv("MINDFLOCK_PHONE_PUSH_FILE", str(store))
    _add("p1")
    pp.update("p1", lambda r: None)
    monkeypatch.setattr(pp, "MAX_ACTIVITIES", 1000)
    ctx = multiprocessing.get_context("fork")
    procs = [ctx.Process(target=_bump, args=(str(store), "p1", s, 25)) for s in (1, 2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
        assert p.exitcode == 0
    pp._CACHE.update(sig=None)
    assert len(pp.get("p1").activities) == 50
