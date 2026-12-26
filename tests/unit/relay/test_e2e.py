"""The end-to-end crypto (relay/mindflock_relay/e2e.py, CONTRACT.md §2-§3)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import json
import tomllib

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from mindflock_relay import e2e

from .conftest import RELAY_DIR, Clock, pair

#: A push secret for tests that are not about it.
S = bytes(range(32))


PID = bytes(range(16))  # a phone uid for these tests (CONTRACT.md §2.9)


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
        e2e.derive(
            stranger, p_pub, computer_public=c_pub, phone_public=p_pub, push_secret=S
        )
    with pytest.raises(e2e.E2EError):
        e2e.derive(
            c, b"\x00" * 31, computer_public=c_pub, phone_public=p_pub, push_secret=S
        )


def test_low_order_public_key_is_refused():
    """X25519 with an all-zero (low-order) point gives an all-zero secret."""
    c = X25519PrivateKey.generate()
    c_pub, zero = e2e.public_bytes(c), bytes(32)
    with pytest.raises(e2e.E2EError):
        e2e.derive(c, zero, computer_public=c_pub, phone_public=zero, push_secret=S)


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
        e2e.aad_activity_state("a" * 32),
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


# --- Live Activities (M5): bound to the activity, the event and an order ---------


AID_A, AID_B = "a" * 32, "b" * 32


def la_blobs(ck, aid, event, seq, *, now, ttl=3600, attrs=None, **over):
    state = {
        **e2e.new_message(
            {"aid": aid, "event": event, "seq": seq, "state": {"n": seq}},
            ttl=ttl,
            now=now,
        ),
        **over,
    }
    c = e2e.seal(ck, e2e.aad_activity_state(aid), state, e2e.ACTIVITY_SIZES)
    a = e2e.seal(
        ck,
        e2e.AAD_ACTIVITY_ATTRIBUTES,
        attrs or e2e.new_message({"aid": aid, "title": "t"}, ttl=ttl, now=now),
        e2e.ACTIVITY_SIZES,
    )
    return a, c


def test_m5_a_state_cannot_be_moved_to_another_activity():
    ck, pk = pair()
    clock = Clock(1_000_000)
    view = e2e.ActivityView(pk, clock=clock)
    a_attrs, a_state = la_blobs(ck, AID_A, "start", 0, now=clock())
    b_attrs, b_state = la_blobs(ck, AID_B, "start", 0, now=clock())
    assert view.draw(a_attrs, a_state)["aid"] == AID_A
    with pytest.raises(e2e.E2EError):
        view.draw(b_attrs, a_state)  # A's state on B's activity does not open


def test_m5_the_event_is_inside_the_sealed_state():
    ck, pk = pair()
    clock = Clock(1_000_000)
    view = e2e.ActivityView(pk, clock=clock)
    a, c = la_blobs(ck, AID_A, "update", 3, now=clock())
    assert view.draw(a, c)["event"] == "update"  # whatever the push's event said
    a, bad = la_blobs(ck, AID_A, "pause", 4, now=clock())
    with pytest.raises(e2e.E2EError, match="event"):
        view.draw(a, bad)


def test_m5_an_older_state_never_replaces_a_newer_one_and_redraws_work():
    ck, pk = pair()
    clock = Clock(1_000_000)
    app_group: dict = {}
    a, s0 = la_blobs(ck, AID_A, "start", 0, now=clock())
    _, s1 = la_blobs(ck, AID_A, "update", 1, now=clock())
    view = e2e.ActivityView(pk, clock=clock, memory=app_group)
    assert view.draw(a, s0)["seq"] == 0
    assert view.draw(a, s0)["seq"] == 0  # the widget redraws the same state
    assert view.draw(a, s1)["seq"] == 1
    # A replay of the start, drawn by a fresh widget process over the same storage.
    again = e2e.ActivityView(pk, clock=clock, memory=app_group)
    assert again.draw(a, s0)["seq"] == 1


def test_m5_an_ended_activity_cannot_be_reopened_by_an_old_start():
    ck, pk = pair()
    clock = Clock(1_000_000)
    view = e2e.ActivityView(pk, clock=clock)
    a, s0 = la_blobs(ck, AID_A, "start", 0, now=clock())
    _, s9 = la_blobs(ck, AID_A, "end", 9, now=clock())
    view.draw(a, s0)
    view.draw(a, s9)
    assert view.draw(a, s0)["event"] == "end"
    assert view.known(AID_A) and view.ended(AID_A)


def test_m5_expired_future_or_unknown_version_states_are_refused():
    ck, pk = pair()
    clock = Clock(1_000_000)
    view = e2e.ActivityView(pk, clock=clock)
    a, old = la_blobs(ck, AID_A, "start", 0, now=clock() - 7200, ttl=3600)
    with pytest.raises(e2e.E2EError, match="expired"):
        view.draw(a, old)
    a, fut = la_blobs(ck, AID_A, "start", 0, now=clock() + e2e.CLOCK_SKEW + 5)
    with pytest.raises(e2e.E2EError):
        view.draw(a, fut)
    a, v1 = la_blobs(ck, AID_A, "start", 0, now=clock(), v=1)
    with pytest.raises(e2e.E2EError, match="version"):
        view.draw(a, v1)
    _, s = la_blobs(ck, AID_A, "start", 0, now=clock())
    bad_attrs = e2e.seal(
        ck,
        e2e.AAD_ACTIVITY_ATTRIBUTES,
        {**e2e.new_message({"aid": AID_A}, ttl=60, now=clock()), "v": 1},
        e2e.ACTIVITY_SIZES,
    )
    with pytest.raises(e2e.E2EError, match="version"):
        view.draw(bad_attrs, s)


def test_m5_memory_is_dropped_once_everything_for_the_activity_has_expired():
    ck, pk = pair()
    clock = Clock(1_000_000)
    view = e2e.ActivityView(pk, clock=clock)
    a, s0 = la_blobs(ck, AID_A, "start", 0, now=clock(), ttl=60)
    view.draw(a, s0)
    clock.advance(61)
    view.prune()
    assert not view.known(AID_A)
    with pytest.raises(e2e.E2EError, match="expired"):
        view.draw(a, s0)


async def test_m5_the_computer_numbers_each_activitys_states():
    from mindflock_relay.client import ComputerClient

    ck, pk = pair()
    sent = []

    async def post(url, headers, body):
        sent.append(json.loads(body))
        return 202, {}, b""

    client = ComputerClient("https://relay.invalid", ck, post, lambda: True)
    for event in ("start", "update", "update", "end"):
        await client.activity(event, AID_A, {"x": 1}, {"title": "t"})
    view = e2e.ActivityView(pk)
    attrs = sent[0]["a"]
    drawn = [view.draw(attrs, b["c"]) for b in sent]
    assert [(d["event"], d["seq"]) for d in drawn] == [
        ("start", 0),
        ("update", 1),
        ("update", 2),
        ("end", 3),
    ]


# --- pairing (M6): both public keys bound to the QR's secret ----------------------


def pairing():
    secret = e2e.new_push_secret()
    c, p = X25519PrivateKey.generate(), X25519PrivateKey.generate()
    return secret, c, p, e2e.public_bytes(c), e2e.public_bytes(p)


def test_m6_an_honest_pairing_passes_both_checks():
    secret, c, p, c_pub, p_pub = pairing()
    assert len(secret) == 32
    proof = e2e.phone_key_proof(secret, p_pub, PID)  # in the pair request
    e2e.check_phone_key(secret, p_pub, PID, proof)  # the computer
    answer = e2e.computer_key_proof(secret, c_pub, p_pub)  # in the pair response
    e2e.check_computer_key(secret, c_pub, p_pub, answer)  # the phone
    ck = e2e.derive(
        c, p_pub, computer_public=c_pub, phone_public=p_pub, push_secret=secret
    )
    pk = e2e.derive(
        p, c_pub, computer_public=c_pub, phone_public=p_pub, push_secret=secret
    )
    assert ck == pk


def test_m6_a_swapped_phone_key_is_refused_by_the_computer():
    secret, _, _, _, p_pub = pairing()
    proof = e2e.phone_key_proof(secret, p_pub, PID)
    mallory = e2e.public_bytes(X25519PrivateKey.generate())
    with pytest.raises(e2e.E2EError, match="phone"):
        e2e.check_phone_key(secret, mallory, PID, proof)
    with pytest.raises(e2e.E2EError, match="phone"):  # its own proof, wrong secret
        e2e.check_phone_key(
            secret, mallory, PID, e2e.phone_key_proof(bytes(32), mallory, PID)
        )
    with pytest.raises(e2e.E2EError, match="phone"):  # the id swapped on the way
        e2e.check_phone_key(secret, p_pub, bytes(16), proof)


def test_m6_a_swapped_computer_key_is_refused_by_the_phone():
    secret, _, _, c_pub, p_pub = pairing()
    mallory = e2e.public_bytes(X25519PrivateKey.generate())
    with pytest.raises(e2e.E2EError, match="computer"):
        e2e.check_computer_key(
            secret, mallory, p_pub, e2e.computer_key_proof(secret, c_pub, p_pub)
        )
    # The computer's proof also covers the phone key the computer received.
    other_phone = e2e.public_bytes(X25519PrivateKey.generate())
    with pytest.raises(e2e.E2EError, match="computer"):
        e2e.check_computer_key(
            secret, c_pub, p_pub, e2e.computer_key_proof(secret, c_pub, other_phone)
        )


def test_m6_the_secret_must_be_32_bytes():
    with pytest.raises(e2e.E2EError):
        e2e.phone_key_proof(b"short", bytes(32), PID)
    with pytest.raises(e2e.E2EError):
        e2e.phone_key_proof(bytes(32), bytes(32), b"short id")


def _load_vector_maker():
    spec = importlib.util.spec_from_file_location(
        "make_vectors", RELAY_DIR / "contract" / "make_vectors.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_committed_vectors_are_current():
    """vectors.toml is what make_vectors.py writes today. This only says the
    file is not stale; ``test_vectors_recomputed_without_e2e`` says it is right."""
    maker = _load_vector_maker()
    committed = (RELAY_DIR / "contract" / "vectors.toml").read_text()
    assert committed == maker.to_toml(maker.build())


def _hkdf_sha256(ikm: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    """RFC 5869 by hand: Extract, then Expand."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    out, block, n = b"", b"", 1
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([n]), hashlib.sha256).digest()
        out, n = out + block, n + 1
    return out[:length]


def test_vectors_recomputed_without_e2e():
    """Every value in vectors.toml from its inputs, with plain hmac/hashlib and
    the cryptography primitives, following CONTRACT.md §2-§3 and never calling
    e2e.py: a mistake in e2e.py that make_vectors.py copied would fail here."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    v = tomllib.loads((RELAY_DIR / "contract" / "vectors.toml").read_text())
    seed = lambda label: hashlib.sha256(label.encode()).digest()  # noqa: E731
    labels = v["labels"]
    raw = serialization.Encoding.Raw, serialization.PublicFormat.Raw
    c_priv = X25519PrivateKey.from_private_bytes(seed(labels["computer"]))
    p_priv = X25519PrivateKey.from_private_bytes(seed(labels["phone"]))
    c_pub, p_pub = c_priv.public_key().public_bytes(
        *raw
    ), p_priv.public_key().public_bytes(*raw)
    assert v["computer_private_hex"] == seed(labels["computer"]).hex()
    assert v["phone_private_hex"] == seed(labels["phone"]).hex()
    assert (v["computer_public_hex"], v["phone_public_hex"]) == (
        c_pub.hex(),
        p_pub.hex(),
    )
    shared = c_priv.exchange(p_priv.public_key())
    assert shared == p_priv.exchange(c_priv.public_key())
    assert v["shared_secret_hex"] == shared.hex()
    secret = seed(labels["push_secret"])
    assert v["push_secret_hex"] == secret.hex()

    salt = b"mindflock-push/v1"
    assert v["hkdf_salt_ascii"] == salt.decode()
    info = lambda label: label + c_pub + p_pub + secret  # noqa: E731
    assert v["hkdf_info_aead_hex"] == info(b"c2p aead key").hex()
    aead_key = _hkdf_sha256(shared, salt, info(b"c2p aead key"), 32)
    sender = _hkdf_sha256(shared, salt, info(b"relay sender token"), 32)
    assert v["aead_key_hex"] == aead_key.hex()
    assert v["sender_token_hex"] == sender.hex()
    assert v["sender_token_sha256_hex"] == hashlib.sha256(sender).hexdigest()

    def blob(aad: bytes, message: str, size: int, nonce: bytes) -> str:
        body = message.encode()
        padded = len(body).to_bytes(2, "big") + body
        padded += bytes(size - len(padded))
        sealed = AESGCM(aead_key).encrypt(nonce, padded, aad)
        return base64.b64encode(b"\x01" + nonce + sealed).decode()

    kind = v["kind"]
    assert v["aad_ascii"] == f"mindflock-push/v2|notify|{kind}"
    assert v["nonce_hex"] == seed(labels["nonce"])[:12].hex()
    assert json.loads(v["message_json"])["v"] == v["contract_version"] == 3
    assert v["blob_base64"] == blob(
        v["aad_ascii"].encode(),
        v["message_json"],
        v["padded_size"],
        bytes.fromhex(v["nonce_hex"]),
    )
    aid = v["activity_id"]
    assert v["activity_state_aad_ascii"] == f"mindflock-push/v2|activity-state|{aid}"
    assert v["activity_nonce_hex"] == seed(labels["activity_nonce"])[:12].hex()
    assert v["activity_state_blob_base64"] == blob(
        v["activity_state_aad_ascii"].encode(),
        v["activity_state_json"],
        v["activity_state_padded_size"],
        bytes.fromhex(v["activity_nonce_hex"]),
    )
    assert v["activity_attributes_aad_ascii"] == "mindflock-push/v2|activity-attributes"
    assert (
        v["activity_attributes_nonce_hex"]
        == seed(labels["attributes_nonce"])[:12].hex()
    )
    attributes = json.loads(v["activity_attributes_json"])
    assert attributes["v"] == 3 and attributes["aid"] == aid
    assert v["activity_attributes_blob_base64"] == blob(
        v["activity_attributes_aad_ascii"].encode(),
        v["activity_attributes_json"],
        v["activity_attributes_padded_size"],
        bytes.fromhex(v["activity_attributes_nonce_hex"]),
    )

    mac = lambda data: hmac.new(secret, data, hashlib.sha256).hexdigest()  # noqa: E731
    phone_uid = seed(labels["phone_uid"])[:16]
    assert v["phone_uid_hex"] == phone_uid.hex()
    phone_proof = mac(b"mindflock-push/v2|phone key|" + p_pub + phone_uid)
    computer_proof = mac(b"mindflock-push/v2|computer key|" + c_pub + p_pub)
    assert v["phone_key_proof_hex"] == phone_proof
    assert v["computer_key_proof_hex"] == computer_proof
    assert json.loads(v["pair_request_push_json"]) == {
        "phone_uid": phone_uid.hex(),
        "push_public_key": p_pub.hex(),
        "push_key_proof": phone_proof,
        "push_contract": 3,
    }
    assert json.loads(v["pair_response_push_json"]) == {
        "push_public_key": c_pub.hex(),
        "push_key_proof": computer_proof,
        "push_contract": 3,
    }


def test_the_vectors_open_with_the_reference_code():
    """The other direction: e2e.py opens and checks what the vectors hold."""
    v = tomllib.loads((RELAY_DIR / "contract" / "vectors.toml").read_text())
    keys = e2e.PushKeys(bytes.fromhex(v["aead_key_hex"]), v["sender_token_hex"])
    opened = e2e.open_sealed(keys, v["aad_ascii"].encode(), v["blob_base64"])
    assert opened["card"]["headline"] == "Example headline"
    assert opened["v"] == e2e.VERSION == v["contract_version"]
    state = e2e.open_sealed(
        keys, v["activity_state_aad_ascii"].encode(), v["activity_state_blob_base64"]
    )
    assert state["aid"] == v["activity_id"] and state["seq"] == 1
    view = e2e.ActivityView(keys, clock=lambda: 1767225600)
    drawn = view.draw(
        v["activity_attributes_blob_base64"], v["activity_state_blob_base64"]
    )
    assert drawn["state"] == {"step": "Example step"}
    secret = bytes.fromhex(v["push_secret_hex"])
    p_pub = bytes.fromhex(v["phone_public_hex"])
    assert (
        e2e.accept_pair_request(secret, json.loads(v["pair_request_push_json"]))
        == p_pub
    )
    assert e2e.accept_pair_response(
        secret, p_pub, json.loads(v["pair_response_push_json"])
    ) == bytes.fromhex(v["computer_public_hex"])
