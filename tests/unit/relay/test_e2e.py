"""The end-to-end crypto (relay/mindflock_relay/e2e.py, CONTRACT.md §2-§3)."""

from __future__ import annotations

import base64
import importlib.util
import tomllib

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from mindflock_relay import e2e

from .conftest import RELAY_DIR, Clock, pair


def test_both_ends_derive_the_same_keys_and_pairings_differ():
    ck, pk = pair()
    assert ck == pk
    assert len(ck.aead_key) == 32 and len(ck.sender_token) == 64
    assert ck.aead_key.hex() != ck.sender_token  # independent HKDF outputs
    other_c, _ = pair()
    assert other_c.aead_key != ck.aead_key and other_c.sender_token != ck.sender_token


def test_keys_do_not_show_in_repr():
    ck, _ = pair()
    assert ck.aead_key.hex() not in repr(ck) and ck.sender_token not in repr(ck)


def test_derive_refuses_keys_that_are_not_this_pairing():
    c, p, stranger = (X25519PrivateKey.generate() for _ in range(3))
    c_pub, p_pub = e2e.public_bytes(c), e2e.public_bytes(p)
    with pytest.raises(e2e.E2EError):
        e2e.derive(stranger, p_pub, computer_public=c_pub, phone_public=p_pub)
    with pytest.raises(e2e.E2EError):
        e2e.derive(c, b"\x00" * 31, computer_public=c_pub, phone_public=p_pub)


def test_low_order_public_key_is_refused():
    """X25519 with an all-zero (low-order) point gives an all-zero secret."""
    c = X25519PrivateKey.generate()
    c_pub, zero = e2e.public_bytes(c), bytes(32)
    with pytest.raises(e2e.E2EError):
        e2e.derive(c, zero, computer_public=c_pub, phone_public=zero)


def test_seal_open_round_trip_and_sizes():
    ck, pk = pair()
    msg = e2e.new_message({"kind": "k-review", "card": {"headline": "x"}}, ttl=60)
    blob = e2e.seal(ck, e2e.aad_notify("k-review"), msg, e2e.NOTIFY_SIZES)
    assert e2e.blob_shape_ok(blob, e2e.NOTIFY_SIZES)
    assert len(base64.b64decode(blob)) == e2e.OVERHEAD + 256
    assert e2e.open_sealed(pk, e2e.aad_notify("k-review"), blob) == msg
    big = e2e.new_message({"kind": "k-review", "card": {"t": "y" * 1500}}, ttl=60)
    blob = e2e.seal(ck, e2e.aad_notify("k-review"), big, e2e.NOTIFY_SIZES)
    assert len(base64.b64decode(blob)) == e2e.OVERHEAD + 2048
    with pytest.raises(e2e.E2EError):
        e2e.seal(ck, b"a", {"t": "z" * 3000}, e2e.NOTIFY_SIZES)
    with pytest.raises(e2e.E2EError):
        e2e.seal(ck, b"a", {"t": "z" * 1100}, e2e.ACTIVITY_SIZES)


def test_blob_cannot_be_moved_to_another_kind_or_field():
    ck, pk = pair()
    msg = e2e.new_message({"kind": "k-question"}, ttl=60)
    blob = e2e.seal(ck, e2e.aad_notify("k-question"), msg, e2e.NOTIFY_SIZES)
    for aad in (
        e2e.aad_notify("k-ship"),
        e2e.AAD_ACTIVITY_STATE,
        e2e.AAD_ACTIVITY_ATTRIBUTES,
    ):
        with pytest.raises(e2e.E2EError):
            e2e.open_sealed(pk, aad, blob)


def test_wrong_key_or_any_changed_byte_fails():
    ck, _ = pair()
    _, stranger = pair()
    blob = e2e.seal(ck, b"aad", {"x": 1}, e2e.NOTIFY_SIZES)
    with pytest.raises(e2e.E2EError):
        e2e.open_sealed(stranger, b"aad", blob)
    raw = bytearray(base64.b64decode(blob))
    for i in (1, 13, len(raw) - 1):  # nonce, ciphertext, tag
        bad = bytearray(raw)
        bad[i] ^= 1
        with pytest.raises(e2e.E2EError):
            e2e.open_sealed(ck, b"aad", base64.b64encode(bytes(bad)).decode())


def test_blob_shape_check_is_strict():
    ck, _ = pair()
    good = e2e.seal(ck, b"a", {"x": 1}, e2e.NOTIFY_SIZES)
    raw = base64.b64decode(good)
    assert not e2e.blob_shape_ok(good, (512,))
    assert not e2e.blob_shape_ok(
        base64.b64encode(b"\x02" + raw[1:]).decode(), e2e.NOTIFY_SIZES
    )
    assert not e2e.blob_shape_ok(base64.b64encode(raw[:-1]).decode(), e2e.NOTIFY_SIZES)
    assert not e2e.blob_shape_ok(
        good.replace("+", "-").replace("/", "_") + "!", e2e.NOTIFY_SIZES
    )
    assert not e2e.blob_shape_ok(12, e2e.NOTIFY_SIZES)
    assert not e2e.blob_shape_ok("héllo", e2e.NOTIFY_SIZES)
    # Plain text padded to a size but not sealed still lacks the version byte.
    assert not e2e.blob_shape_ok(
        base64.b64encode(b"x" * (256 + 29)).decode(), e2e.NOTIFY_SIZES
    )


def test_padding_is_unambiguous():
    for n in (0, 1, 253, 254):
        padded = e2e.pad(b"q" * n, e2e.NOTIFY_SIZES)
        assert len(padded) == 256 and e2e.unpad(padded) == b"q" * n
    assert len(e2e.pad(b"q" * 255, e2e.NOTIFY_SIZES)) == 512
    with pytest.raises(e2e.E2EError):
        e2e.unpad(b"\x00\x01q\x01")  # non-zero padding byte


def test_phone_inbox_refuses_replay_expired_future_and_wrong_kind():
    ck, pk = pair()
    clock = Clock(1_000_000)
    inbox = e2e.PhoneInbox(pk, clock=clock)

    def blob(kind="k-stop", **over):
        msg = {**e2e.new_message({"kind": kind}, ttl=600, now=clock()), **over}
        return e2e.seal(ck, e2e.aad_notify(kind), msg, e2e.NOTIFY_SIZES)

    b = blob()
    assert inbox.open_notify("k-stop", b)["kind"] == "k-stop"
    with pytest.raises(e2e.E2EError, match="seen before"):
        inbox.open_notify("k-stop", b)
    with pytest.raises(e2e.E2EError, match="expired"):
        inbox.open_notify("k-stop", blob(exp=int(clock()) - 1))
    with pytest.raises(e2e.E2EError, match="future"):
        inbox.open_notify("k-stop", blob(iat=int(clock()) + e2e.CLOCK_SKEW + 5))
    # The sealed kind differs from the push's kind (sealed under the push's AAD).
    msg = e2e.new_message({"kind": "k-ship"}, ttl=600, now=clock())
    mixed = e2e.seal(ck, e2e.aad_notify("k-stop"), msg, e2e.NOTIFY_SIZES)
    with pytest.raises(e2e.E2EError, match="kind"):
        inbox.open_notify("k-stop", mixed)
    # Seen ids are dropped once they expire (memory stays bounded).
    clock.advance(601)
    inbox.open_notify("k-stop", blob())
    assert len(inbox.seen) == 1


def test_activity_state_and_attributes_must_match():
    ck, pk = pair()
    inbox = e2e.PhoneInbox(pk)
    state = e2e.seal(
        ck,
        e2e.AAD_ACTIVITY_STATE,
        e2e.new_message({"aid": "a" * 32}, ttl=60),
        e2e.ACTIVITY_SIZES,
    )
    attrs = e2e.seal(
        ck,
        e2e.AAD_ACTIVITY_ATTRIBUTES,
        e2e.new_message({"aid": "b" * 32}, ttl=60),
        e2e.ACTIVITY_SIZES,
    )
    with pytest.raises(e2e.E2EError, match="different activities"):
        inbox.open_activity(state, attrs)


def _load_vector_maker():
    spec = importlib.util.spec_from_file_location(
        "make_vectors", RELAY_DIR / "contract" / "make_vectors.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_committed_vectors_match_the_code():
    """vectors.toml is what the Swift side checks against; it must be current."""
    maker = _load_vector_maker()
    committed = (RELAY_DIR / "contract" / "vectors.toml").read_text()
    assert committed == maker.to_toml(maker.build())
    v = tomllib.loads(committed)
    keys = e2e.PushKeys(bytes.fromhex(v["aead_key_hex"]), v["sender_token_hex"])
    opened = e2e.open_sealed(keys, v["aad_ascii"].encode(), v["blob_base64"])
    assert opened["card"]["headline"] == "Example headline"
