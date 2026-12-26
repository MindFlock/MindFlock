"""The computer's copy of the push crypto (``backend/web/core/push_e2e.py``).

Byte for byte against ``relay/contract/vectors.toml``, and against the
reference ``relay/mindflock_relay/e2e.py`` in both directions: what this copy
makes, the reference opens and accepts; what the reference makes, this copy
opens and accepts. Every row of §2.7's table gets the same decision from both.
No network, no MindFlock home.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import tomllib
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from backend.web.core import push_e2e as pe

RELAY_DIR = Path(__file__).resolve().parents[2] / "relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

from mindflock_relay import e2e as ref  # noqa: E402

V = tomllib.loads((RELAY_DIR / "contract" / "vectors.toml").read_text())
H = bytes.fromhex


def _priv(hex_: str) -> X25519PrivateKey:
    return X25519PrivateKey.from_private_bytes(H(hex_))


def _vector_keys() -> pe.PushKeys:
    cpriv = _priv(V["computer_private_hex"])
    return pe.derive(
        cpriv,
        H(V["phone_public_hex"]),
        computer_public=H(V["computer_public_hex"]),
        phone_public=H(V["phone_public_hex"]),
        push_secret=H(V["push_secret_hex"]),
    )


# --- the vectors ------------------------------------------------------------------


def test_constants_are_the_contracts():
    assert pe.VERSION == V["contract_version"] == ref.VERSION == 3
    assert pe.SALT == V["hkdf_salt_ascii"].encode() == ref.SALT
    for name in (
        "VERSION_BYTE",
        "LABEL_AEAD",
        "LABEL_SENDER",
        "NONCE_LEN",
        "TAG_LEN",
        "OVERHEAD",
        "NOTIFY_SIZES",
        "ACTIVITY_SIZES",
        "PUSH_SECRET_LEN",
        "PHONE_UID_LEN",
        "AAD_PREFIX",
        "AAD_ACTIVITY_ATTRIBUTES",
        "LABEL_PHONE_KEY",
        "LABEL_COMPUTER_KEY",
        "CONTRACT_FIELD",
        "NO_PUSH",
        "PUSH_FIELDS",
        "PAIR_REFUSED_STATUS",
        "PAIR_REFUSED",
        "MSG_VERSION",
    ):
        assert getattr(pe, name) == getattr(ref, name), name
    from mindflock_relay import client as ref_client

    assert (pe.NOTIFY_TTL, pe.ACTIVITY_TTL) == (
        ref_client.NOTIFY_TTL,
        ref_client.ACTIVITY_TTL,
    )


def test_keys_and_shared_secret_match_the_vectors():
    cpriv, ppriv = _priv(V["computer_private_hex"]), _priv(V["phone_private_hex"])
    assert pe.public_bytes(cpriv).hex() == V["computer_public_hex"]
    assert pe.public_bytes(ppriv).hex() == V["phone_public_hex"]
    assert pe.private_bytes(cpriv).hex() == V["computer_private_hex"]
    assert pe.public_bytes(pe.private_from_bytes(H(V["computer_private_hex"]))) == H(
        V["computer_public_hex"]
    )
    shared = cpriv.exchange(ppriv.public_key())
    assert shared.hex() == V["shared_secret_hex"]


def test_derive_matches_the_vectors_from_both_ends():
    keys = _vector_keys()
    assert keys.aead_key.hex() == V["aead_key_hex"]
    assert keys.sender_token == V["sender_token_hex"]
    assert pe.token_hash(keys.sender_token).hex() == V["sender_token_sha256_hex"]
    assert pe.push_id(keys.sender_token) == V["sender_token_sha256_hex"][:16]
    phone_side = pe.derive(
        _priv(V["phone_private_hex"]),
        H(V["computer_public_hex"]),
        computer_public=H(V["computer_public_hex"]),
        phone_public=H(V["phone_public_hex"]),
        push_secret=H(V["push_secret_hex"]),
    )
    assert phone_side == keys
    info = pe.LABEL_AEAD + H(V["computer_public_hex"]) + H(V["phone_public_hex"])
    assert (info + H(V["push_secret_hex"])).hex() == V["hkdf_info_aead_hex"]


def test_proofs_match_the_vectors():
    secret, uid = H(V["push_secret_hex"]), H(V["phone_uid_hex"])
    ppub, cpub = H(V["phone_public_hex"]), H(V["computer_public_hex"])
    assert pe.phone_key_proof(secret, ppub, uid).hex() == V["phone_key_proof_hex"]
    assert (
        pe.computer_key_proof(secret, cpub, ppub).hex() == V["computer_key_proof_hex"]
    )
    pe.check_phone_key(secret, ppub, uid, H(V["phone_key_proof_hex"]))
    with pytest.raises(pe.E2EError):
        pe.check_phone_key(secret, ppub, bytes(16), H(V["phone_key_proof_hex"]))


def test_pair_fields_match_the_vectors():
    secret = H(V["push_secret_hex"])
    request = json.loads(V["pair_request_push_json"])
    assert pe.accept_pair_request(secret, request) == H(V["phone_public_hex"])
    answer = pe.pair_response_fields(
        secret, H(V["computer_public_hex"]), H(V["phone_public_hex"])
    )
    assert json.dumps(answer, separators=(",", ":")) == V["pair_response_push_json"]


def test_aads_match_the_vectors():
    assert pe.aad_notify(V["kind"]).decode() == V["aad_ascii"]
    assert (
        pe.aad_activity_state(V["activity_id"]).decode()
        == V["activity_state_aad_ascii"]
    )
    assert pe.AAD_ACTIVITY_ATTRIBUTES.decode() == V["activity_attributes_aad_ascii"]


@pytest.mark.parametrize(
    "msg,aad,nonce,blob,size,sizes",
    [
        (
            "message_json",
            "aad_ascii",
            "nonce_hex",
            "blob_base64",
            "padded_size",
            pe.NOTIFY_SIZES,
        ),
        (
            "activity_state_json",
            "activity_state_aad_ascii",
            "activity_nonce_hex",
            "activity_state_blob_base64",
            "activity_state_padded_size",
            pe.ACTIVITY_SIZES,
        ),
        (
            "activity_attributes_json",
            "activity_attributes_aad_ascii",
            "activity_attributes_nonce_hex",
            "activity_attributes_blob_base64",
            "activity_attributes_padded_size",
            pe.ACTIVITY_SIZES,
        ),
    ],
)
def test_sealed_blobs_match_the_vectors(msg, aad, nonce, blob, size, sizes):
    keys = _vector_keys()
    message = json.loads(V[msg])
    assert pe.encode_message(message).decode() == V[msg]
    sealed = pe.seal(keys, V[aad].encode(), message, sizes, nonce=H(V[nonce]))
    assert sealed == V[blob]
    assert len(base64.b64decode(sealed)) - pe.OVERHEAD == V[size]
    assert pe.open_sealed(keys, V[aad].encode(), V[blob]) == message


# --- refusals ---------------------------------------------------------------------


def test_an_all_zero_shared_secret_is_refused():
    """A low-order phone key (all zero, or another small-order point) gives
    an all-zero X25519 result: refused, never derived."""
    own = X25519PrivateKey.generate()
    cpub = pe.public_bytes(own)
    for low in (bytes(32), b"\x01" + bytes(31)):
        with pytest.raises(pe.E2EError):
            pe.derive(
                own, low, computer_public=cpub, phone_public=low, push_secret=b"s" * 32
            )


def test_a_low_order_key_with_a_good_proof_refuses_the_pairing():
    secret, uid, low = b"s" * 32, b"u" * 16, bytes(32)
    request = {
        "phone_uid": uid.hex(),
        "push_public_key": low.hex(),
        "push_key_proof": pe.phone_key_proof(secret, low, uid).hex(),
        "push_contract": 3,
    }
    got = pe.computer_pair(secret, request)
    assert (got.outcome, got.status, got.answer) == (pe.REFUSE, 403, pe.PAIR_REFUSED)
    assert got.private is None and got.keys is None


@pytest.mark.parametrize("value", [None, 2, 4, "3", 3.0, True, [3]])
def test_only_the_json_number_3_is_this_version(value):
    with pytest.raises(pe.ContractMismatch):
        pe.check_contract(value)
    pe.check_contract(3)


def test_derive_refuses_keys_that_are_not_this_pairings():
    own, other = X25519PrivateKey.generate(), X25519PrivateKey.generate()
    stranger = pe.public_bytes(X25519PrivateKey.generate())
    with pytest.raises(pe.E2EError):
        pe.derive(
            own,
            pe.public_bytes(other),
            computer_public=stranger,
            phone_public=pe.public_bytes(other),
            push_secret=b"s" * 32,
        )
    with pytest.raises(pe.E2EError):
        pe.derive(
            own,
            pe.public_bytes(other),
            computer_public=pe.public_bytes(own),
            phone_public=pe.public_bytes(other),
            push_secret=b"short",
        )


def test_pad_refuses_what_fits_no_size_and_open_refuses_tampering():
    keys = _vector_keys()
    with pytest.raises(pe.E2EError):
        pe.pad(b"x" * 2047, pe.NOTIFY_SIZES)
    assert len(pe.pad(b"x" * 254, pe.NOTIFY_SIZES)) == 256
    assert len(pe.pad(b"x" * 255, pe.NOTIFY_SIZES)) == 512
    blob = pe.seal(keys, pe.aad_notify("k-stop"), {"a": 1}, pe.NOTIFY_SIZES)
    with pytest.raises(pe.E2EError):
        pe.open_sealed(keys, pe.aad_notify("k-ship"), blob)
    raw = bytearray(base64.b64decode(blob))
    raw[-1] ^= 1
    with pytest.raises(pe.E2EError):
        pe.open_sealed(keys, pe.aad_notify("k-stop"), base64.b64encode(raw).decode())


def test_errors_and_reprs_hold_no_key():
    keys = _vector_keys()
    assert V["aead_key_hex"] not in repr(keys) and V["sender_token_hex"] not in repr(
        keys
    )
    got = pe.computer_pair(
        H(V["push_secret_hex"]), json.loads(V["pair_request_push_json"])
    )
    text = repr(got)
    assert got.keys.sender_token not in text and V["phone_uid_hex"] not in text
    try:
        pe.check_phone_key(H(V["push_secret_hex"]), b"p" * 32, b"u" * 16, b"x" * 32)
    except pe.E2EError as err:
        assert V["push_secret_hex"] not in str(err)


# --- against the reference, both directions --------------------------------------


def test_a_reference_phone_pairs_with_this_computer_and_both_derive_alike():
    secret, uid = ref.new_push_secret(), ref.new_phone_uid()
    private, request = ref.phone_request(secret, uid)
    mine = pe.computer_pair(secret, dict(request, ticket="t"))
    assert mine.outcome == pe.PUSH and mine.phone_uid == uid
    phone = ref.phone_pair(secret, private, mine.answer, mine.status)
    assert phone.outcome == ref.PUSH
    assert phone.keys.aead_key == mine.keys.aead_key
    assert phone.keys.sender_token == mine.keys.sender_token
    # The computer's private key, kept as raw bytes, still opens this pairing.
    again = pe.private_from_bytes(pe.private_bytes(mine.private))
    assert pe.public_bytes(again).hex() == mine.answer["push_public_key"]


def test_a_reference_computer_answer_is_accepted_here_and_this_ones_there():
    """The other direction: the reference computer's decision on a request,
    checked with this copy's ``accept_pair_request`` and proofs."""
    secret, uid = ref.new_push_secret(), ref.new_phone_uid()
    ppriv, request = ref.phone_request(secret, uid)
    assert pe.accept_pair_request(secret, request) == ref.public_bytes(ppriv)
    theirs = ref.computer_pair(secret, request)
    cpub = H(theirs.answer["push_public_key"])
    assert theirs.answer == pe.pair_response_fields(
        secret, cpub, ref.public_bytes(ppriv)
    )


def test_notes_sealed_here_open_in_the_reference_phone_and_back():
    secret, uid = ref.new_push_secret(), ref.new_phone_uid()
    private, request = ref.phone_request(secret, uid)
    mine = pe.computer_pair(secret, request)
    phone = ref.phone_pair(secret, private, mine.answer)
    msg = pe.new_message(
        {"kind": "k-permission", "card": {"id": "c1", "headline": "Héllo"}},
        ttl=pe.NOTIFY_TTL,
    )
    blob = pe.seal(mine.keys, pe.aad_notify("k-permission"), msg, pe.NOTIFY_SIZES)
    assert ref.blob_shape_ok(blob, ref.NOTIFY_SIZES)
    inbox = ref.PhoneInbox(phone.keys)
    assert inbox.open_notify("k-permission", blob) == msg
    # Live Activity: attributes and a state, through the reference widget.
    aid = pe.new_activity_id()
    attrs = pe.new_message({"aid": aid, "title": "S"}, ttl=pe.ACTIVITY_TTL)
    state = pe.new_message(
        {"aid": aid, "event": "start", "seq": 0, "state": {}}, ttl=pe.ACTIVITY_TTL
    )
    view = ref.ActivityView(phone.keys)
    drawn = view.draw(
        pe.seal(mine.keys, pe.AAD_ACTIVITY_ATTRIBUTES, attrs, pe.ACTIVITY_SIZES),
        pe.seal(mine.keys, pe.aad_activity_state(aid), state, pe.ACTIVITY_SIZES),
    )
    assert drawn == state
    # And back: the reference seals, this copy opens.
    theirs = ref.seal(phone.keys, ref.aad_notify("clear"), {"x": "y"}, ref.NOTIFY_SIZES)
    assert pe.open_sealed(mine.keys, pe.aad_notify("clear"), theirs) == {"x": "y"}


def _rows(secret, uid):
    """One request per row the computer decides (§2.7)."""
    priv, full = ref.phone_request(secret, uid)
    bad_proof = dict(full, push_key_proof="00" * 32)
    return {
        "row1_typed_code": {"phone_uid": uid.hex()},
        "row3_no_push_field": {},
        "row4_no_version": {k: v for k, v in full.items() if k != "push_contract"},
        "row4_version_2": dict(full, push_contract=2),
        "row4_version_text": dict(full, push_contract="3"),
        "row7_bad_proof": bad_proof,
        "row7_no_proof": {k: v for k, v in full.items() if k != "push_key_proof"},
        "row7_no_uid": {k: v for k, v in full.items() if k != "phone_uid"},
        "row7_upper_uid": dict(full, phone_uid=uid.hex().upper()),
        "row7_short_key": dict(full, push_public_key="ab" * 31),
        "row7_other_uid": dict(full, phone_uid=ref.new_phone_uid().hex()),
        "row9": full,
    }


def test_every_row_gets_the_reference_computers_decision():
    secret, uid = ref.new_push_secret(), ref.new_phone_uid()
    for name, request in _rows(secret, uid).items():
        for s in (secret, None):  # None: row 2 (no secret for the code)
            mine, theirs = pe.computer_pair(s, request), ref.computer_pair(s, request)
            assert mine.outcome == theirs.outcome, (name, s is None)
            assert mine.status == theirs.status, (name, s is None)
            assert mine.message == theirs.message or (
                theirs.outcome == ref.REFUSE and mine.message is None
            ), name
            assert mine.phone_uid == theirs.phone_uid, name
            if mine.outcome == pe.PUSH:
                assert set(mine.answer) == set(theirs.answer)
            else:
                assert mine.answer == theirs.answer, (name, s is None)
                assert mine.private is None and mine.keys is None


def test_token_hash_is_sha256_of_the_raw_token():
    tok = "ab" * 32
    assert pe.token_hash(tok) == hashlib.sha256(H(tok)).digest() == ref.token_hash(tok)


def test_the_own_all_zero_check_holds_even_if_the_library_did_not():
    """``cryptography`` refuses an all-zero X25519 result itself today; this
    copy checks again, so a library that returned zeros could not slip one
    through."""
    real = X25519PrivateKey.generate()

    class ZeroExchange:
        def public_key(self):
            return real.public_key()

        def exchange(self, _peer):
            return bytes(32)

    peer = pe.public_bytes(X25519PrivateKey.generate())
    with pytest.raises(pe.E2EError):
        pe.derive(
            ZeroExchange(),
            peer,
            computer_public=pe.public_bytes(real),
            phone_public=peer,
            push_secret=b"s" * 32,
        )
