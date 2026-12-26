"""End-to-end encryption between a computer and a phone (CONTRACT.md §2, §3).

Contract version 3 (CONTRACT.md "Versions"): messages carry ``"v": 3``; the
QR's push secret is part of the HKDF info, so a pairing that skips the key
checks (``check_phone_key``, ``check_computer_key``) fails closed: whoever
swapped a key still cannot derive the keys the other end uses; the pair
request and response carry ``"push_contract": 3`` and each end refuses push
set-up on any other value (``accept_pair_request``, ``ContractMismatch``); the
phone's key proof also covers the phone's id (``phone_key_proof``, §2.9).
Unchanged since version 2: every AAD and proof label (``mindflock-push/v2|…``,
which names the AAD layout), the HKDF salt and labels, and the blob's version
byte.

This module is the reference for both ends. The relay itself never calls
``seal`` or ``open_sealed`` and never holds a key: it only checks that a blob
has the shape below (``blob_shape_ok``). The computer (T-153) may copy this file
as it is; it needs nothing but the standard library and ``cryptography``.

Key agreement, once per pairing (CONTRACT.md §2):

    shared   = X25519(own private key, other side's public key)
    salt     = b"mindflock-push/v1"
    info     = label || computer_public (32 bytes) || phone_public (32 bytes)
               || push_secret (the QR's 32 bytes)
    aead_key = HKDF-SHA256(shared, salt, info with label b"c2p aead key", 32)
    sender   = HKDF-SHA256(shared, salt, info with label b"relay sender token", 32)

``aead_key`` locks every push; only the computer and the phone have it.
``sender`` (as 64 lowercase hex characters) is the credential both present to
the relay; the relay stores only its SHA-256, and neither the lock key nor the
shared secret can be worked out from it (independent HKDF outputs).

A sealed blob (CONTRACT.md §3), sent base64 (standard alphabet, with padding):

    0x01 || nonce (12 random bytes) || AES-256-GCM(aead_key, nonce, padded, aad) || tag (16)
    padded = uint16 big-endian length of the JSON || the JSON || zero bytes,
             filled up to the smallest allowed size (256, 512, 1024 or 2048)

The AAD names where the blob may be used, so a relay cannot move a blob from
one kind or field to another, or a Live Activity state from one activity to
another, without the phone refusing it.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

#: The contract version, inside every message as ``v`` (CONTRACT.md "Versions").
VERSION = 3
#: The blob layout's version byte (unchanged since contract version 1).
VERSION_BYTE = b"\x01"
SALT = b"mindflock-push/v1"
LABEL_AEAD = b"c2p aead key"
LABEL_SENDER = b"relay sender token"
NONCE_LEN = 12
TAG_LEN = 16
LEN_PREFIX = 2
OVERHEAD = len(VERSION_BYTE) + NONCE_LEN + TAG_LEN  # 29

#: Padded plaintext sizes. A notification may use any; a Live Activity blob at
#: most 1024, so a start push (two blobs) stays under Apple's 4096-byte limit.
NOTIFY_SIZES: Tuple[int, ...] = (256, 512, 1024, 2048)
ACTIVITY_SIZES: Tuple[int, ...] = (256, 512, 1024)

#: How far a phone accepts an ``iat`` in the future (clock drift), seconds.
CLOCK_SKEW = 300

#: The QR's push secret (CONTRACT.md §2.6), also part of the HKDF info.
PUSH_SECRET_LEN = 32
#: The phone's own random id (CONTRACT.md §2.9): 16 bytes, made once, kept in
#: the Keychain, sent only to the computer in the pair request (``phone_uid``,
#: 32 lowercase hex) and covered by the phone's key proof.
PHONE_UID_LEN = 16


class E2EError(ValueError):
    """A blob could not be made or opened, or a pairing's push fields failed a
    check. The message never holds plaintext."""


class ContractMismatch(E2EError):
    """The other end speaks another contract version (CONTRACT.md §2.7): pair
    without push and tell the person. Every other ``E2EError`` from the pairing
    checks means refuse the whole pairing (§2.6.3, §2.6.5)."""


# --- AAD ----------------------------------------------------------------------


AAD_PREFIX = b"mindflock-push/v2|"


def aad_notify(kind: str) -> bytes:
    """AAD for a notification (alert or background) of card kind ``kind``."""
    return AAD_PREFIX + b"notify|" + kind.encode("ascii")


def aad_activity_state(activity_id: str) -> bytes:
    """AAD for one Live Activity's ``content-state``: names the activity, so a
    state sealed for one activity does not open as another's."""
    return AAD_PREFIX + b"activity-state|" + activity_id.encode("ascii")


AAD_ACTIVITY_ATTRIBUTES = AAD_PREFIX + b"activity-attributes"

#: Events a Live Activity state may carry, sealed inside it.
ACTIVITY_EVENTS = ("start", "update", "end")
ACTIVITY_ID = re.compile(r"[0-9a-f]{32}")


# --- keys ---------------------------------------------------------------------


def public_bytes(private: X25519PrivateKey) -> bytes:
    return private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )


@dataclass(frozen=True)
class PushKeys:
    """What one pairing yields on both ends."""

    aead_key: bytes = field(repr=False)
    sender_token: str = field(repr=False)  # 64 lowercase hex characters


def _hkdf(
    shared: bytes, label: bytes, computer_pub: bytes, phone_pub: bytes, secret: bytes
) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=SALT,
        info=label + computer_pub + phone_pub + secret,
    ).derive(shared)


def derive(
    own_private: X25519PrivateKey,
    peer_public: bytes,
    *,
    computer_public: bytes,
    phone_public: bytes,
    push_secret: bytes,
) -> PushKeys:
    """Derive the pairing's keys. Both ends get the same result.

    ``computer_public`` and ``phone_public`` are the two raw 32-byte public keys
    in that fixed order, whichever end is calling; ``push_secret`` is the QR's
    32 bytes (CONTRACT.md §2.6). A pairing without one cannot derive push keys.
    """
    if len(peer_public) != 32 or len(computer_public) != 32 or len(phone_public) != 32:
        raise E2EError("public keys are 32 raw bytes")
    if not isinstance(push_secret, bytes) or len(push_secret) != PUSH_SECRET_LEN:
        raise E2EError("the push secret is 32 bytes")
    own_pub = public_bytes(own_private)
    if own_pub not in (computer_public, phone_public) or peer_public not in (
        computer_public,
        phone_public,
    ):
        raise E2EError("the keys given are not this pairing's")
    try:
        shared = own_private.exchange(X25519PublicKey.from_public_bytes(peer_public))
    except ValueError as exc:  # cryptography refuses an all-zero result
        raise E2EError("key agreement failed") from exc
    if shared == bytes(32):
        raise E2EError("key agreement failed")
    args = (computer_public, phone_public, push_secret)
    return PushKeys(
        aead_key=_hkdf(shared, LABEL_AEAD, *args),
        sender_token=_hkdf(shared, LABEL_SENDER, *args).hex(),
    )


def token_hash(sender_token: str) -> bytes:
    """What the relay stores for a sender token: SHA-256 of its 32 raw bytes."""
    return hashlib.sha256(bytes.fromhex(sender_token)).digest()


# --- pairing: both public keys bound to the QR's secret (CONTRACT.md §2.6) ---------

LABEL_PHONE_KEY = AAD_PREFIX + b"phone key|"
LABEL_COMPUTER_KEY = AAD_PREFIX + b"computer key|"


def new_push_secret() -> bytes:
    """The QR's push secret: 32 random bytes, shown only in the QR."""
    return os.urandom(PUSH_SECRET_LEN)


def new_phone_uid() -> bytes:
    """The phone's id: 16 random bytes, made once per phone (CONTRACT.md §2.9)."""
    return os.urandom(PHONE_UID_LEN)


def _id_ok(phone_uid: bytes) -> bytes:
    if not isinstance(phone_uid, bytes) or len(phone_uid) != PHONE_UID_LEN:
        raise E2EError("the phone uid is 16 bytes")
    return phone_uid


def _mac(secret: bytes, data: bytes) -> bytes:
    if len(secret) != PUSH_SECRET_LEN:
        raise E2EError("the push secret is 32 bytes")
    return hmac.new(secret, data, hashlib.sha256).digest()


def phone_key_proof(secret: bytes, phone_public: bytes, phone_uid: bytes) -> bytes:
    """Sent by the phone with its public key in the pair request; it covers
    the phone's id too, so nobody on the way can change which pairing a new
    one replaces (CONTRACT.md §2.9)."""
    return _mac(secret, LABEL_PHONE_KEY + phone_public + _id_ok(phone_uid))


def computer_key_proof(
    secret: bytes, computer_public: bytes, phone_public: bytes
) -> bytes:
    """Sent by the computer with its public key in the pair response; it covers
    the phone key the computer received, too."""
    return _mac(secret, LABEL_COMPUTER_KEY + computer_public + phone_public)


def check_phone_key(
    secret: bytes, phone_public: bytes, phone_uid: bytes, proof: bytes
) -> None:
    """The computer's check of the pair request. Refuse the pairing if it raises."""
    expected = phone_key_proof(secret, phone_public, phone_uid)
    if not hmac.compare_digest(expected, proof):
        raise E2EError("the phone's key does not match the QR")


def check_computer_key(
    secret: bytes, computer_public: bytes, phone_public: bytes, proof: bytes
) -> None:
    """The phone's check of the pair response. Refuse the pairing if it raises."""
    expected = computer_key_proof(secret, computer_public, phone_public)
    if not hmac.compare_digest(expected, proof):
        raise E2EError("the computer's key does not match the QR")


# --- pairing: the push fields of the pair request and response (CONTRACT.md §2.7) --

#: Both the pair request and the pair response carry the contract version.
#: Version 2 had no such field, and its proofs use the same labels as version
#: 3, so without it a version 2 end and a version 3 end would pair, derive
#: different keys and silently get no notifications.
CONTRACT_FIELD = "push_contract"


def check_contract(theirs: Any) -> None:
    """Raise ``ContractMismatch``, in plain words, unless the other end speaks
    this version. A missing field is version 2. A mismatch means no push, not
    a refused pairing: the field is outside the proofs, so it may have been
    removed in transit (CONTRACT.md §2.7)."""
    if type(theirs) is not int or theirs != VERSION:
        shown = theirs if type(theirs) is int else 2 if theirs is None else "unknown"
        raise ContractMismatch(
            "the phone and the computer use different versions of MindFlock's "
            f"notification code (this one {VERSION}, the other {shown}): update "
            "the older one, then pair again to get notifications"
        )


def _key_hex(value: Any, what: str) -> bytes:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise E2EError(f"{what} is not 64 lowercase hex characters")
    return bytes.fromhex(value)


def pair_request_fields(
    secret: bytes, phone_public: bytes, phone_uid: bytes
) -> Dict[str, Any]:
    """What the phone adds to the pair request (CONTRACT.md §2.2, §2.6, §2.7,
    §2.9)."""
    return {
        "phone_uid": _id_ok(phone_uid).hex(),
        "push_public_key": phone_public.hex(),
        "push_key_proof": phone_key_proof(secret, phone_public, phone_uid).hex(),
        CONTRACT_FIELD: VERSION,
    }


def _phone_uid_hex(value: Any) -> bytes:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise E2EError("phone_uid is not 32 lowercase hex characters")
    return bytes.fromhex(value)


def pair_response_fields(
    secret: bytes, computer_public: bytes, phone_public: bytes
) -> Dict[str, Any]:
    """What the computer adds to the pair response."""
    return {
        "push_public_key": computer_public.hex(),
        "push_key_proof": computer_key_proof(
            secret, computer_public, phone_public
        ).hex(),
        CONTRACT_FIELD: VERSION,
    }


def accept_pair_request(secret: bytes, fields: Dict[str, Any]) -> bytes:
    """The computer's checks of the pair request, in order: the version, then
    the phone's key against the QR. Returns the phone's public key.

    ``ContractMismatch``: the phone speaks another version; pair without push,
    make no push key, and tell the person (CONTRACT.md §2.7). Any other
    ``E2EError`` (a key or proof that is malformed, or a proof that does not
    match the QR): refuse the whole pairing, not only push, and make no key
    (§2.6.3)."""
    check_contract(fields.get(CONTRACT_FIELD))
    phone_public = _key_hex(fields.get("push_public_key"), "push_public_key")
    check_phone_key(
        secret,
        phone_public,
        _phone_uid_hex(fields.get("phone_uid")),
        _key_hex(fields.get("push_key_proof"), "push_key_proof"),
    )
    return phone_public


def accept_pair_response(
    secret: bytes, phone_public: bytes, fields: Dict[str, Any]
) -> bytes:
    """The phone's checks of the pair response, in the same order. Returns the
    computer's public key.

    ``ContractMismatch``: pair without push, delete the new key pair, and tell
    the person (CONTRACT.md §2.7). Any other ``E2EError``: refuse the whole
    pairing and delete the new key pair (§2.6.5)."""
    check_contract(fields.get(CONTRACT_FIELD))
    computer_public = _key_hex(fields.get("push_public_key"), "push_public_key")
    check_computer_key(
        secret,
        computer_public,
        phone_public,
        _key_hex(fields.get("push_key_proof"), "push_key_proof"),
    )
    return computer_public


# --- pairing: every case of CONTRACT.md §2.7's table ---------------------------

#: The ``push`` value of a pair response that sets up no push on purpose: the
#: computer holds no push secret for this code, or saw another contract
#: version. It carries ``push_contract`` too and no key or proof. The phone
#: reads it as "pair without push", never as a forged pairing.
NO_PUSH = "none"
PUSH_FIELDS = ("push_public_key", "push_key_proof", CONTRACT_FIELD, "push")
#: A refused pairing (CONTRACT.md §2.7, row 7): the computer answers this
#: status and body, creates no session or credential, and makes no key.
PAIR_REFUSED_STATUS = 403
PAIR_REFUSED = {"error": "pair_refused"}

#: What each end tells the person (CONTRACT.md §2.7). T-151 and T-155 word them
#: in the app's voice; the meaning must stay.
MSG_VERSION = (
    "This phone and this computer use different versions of MindFlock's "
    "notification code. Update the older one, then pair again to get "
    "notifications."
)
MSG_NOT_SET_UP = (
    "Notifications were not set up for this computer. Pair again from the QR "
    "code on the computer to get them."
)
MSG_REFUSED = (
    "Pairing refused: the keys did not match the QR code, so someone may be "
    "changing the connection. Nothing was paired. Try again from the QR code."
)
MSG_REFUSED_PHONE = MSG_REFUSED + " If the computer lists this phone, remove it there."

PUSH, NO_PUSH_SET_UP, REFUSE = "push", "no_push", "refuse"


@dataclass(frozen=True)
class ComputerPairing:
    """The computer's decision on one pair request (``computer_pair``).

    ``outcome`` is ``PUSH``, ``NO_PUSH_SET_UP`` (the pairing goes ahead
    without notifications) or ``REFUSE`` (refuse the whole pairing).
    ``answer`` holds the push fields to put in the pair response (empty for
    none at all), or for ``REFUSE`` the whole body of the 403 answer. ``private`` and ``keys`` exist only for ``PUSH``: the
    computer makes no push key in any other case. ``message``: what to tell
    the person on the computer, or None."""

    outcome: str
    answer: Dict[str, Any] = field(default_factory=dict)
    message: Optional[str] = None
    private: Optional[X25519PrivateKey] = field(default=None, repr=False)
    keys: Optional[PushKeys] = field(default=None, repr=False)
    #: The HTTP status of the pair response: 200, or ``PAIR_REFUSED_STATUS``
    #: with ``answer`` = ``PAIR_REFUSED`` for ``REFUSE``.
    status: int = 200
    #: The phone's uid, only in row 9 (``PUSH``), where the phone's key proof
    #: covering it was checked: a pairing with a uid the computer already holds
    #: replaces the old one (CONTRACT.md §2.9, ``client.replace_pairing``).
    #: None in every other row, whatever the request said: its uid was not
    #: checked, so nothing is replaced or revoked and both pairings stay.
    phone_uid: Optional[bytes] = None


@dataclass(frozen=True)
class PhonePairing:
    """The phone's decision on one pair response (``phone_pair``).

    ``keys`` exist only for ``PUSH``; in every other case the phone deletes
    the key pair it made for this pairing. In every case it deletes the push
    secret now. ``tell_computer``: the computer made a push key that the
    phone will not use, so the phone **must** tell it "no push" through the
    computer's own API (CONTRACT.md §2.7), keeping that owed until the
    computer has it."""

    outcome: str
    message: Optional[str] = None
    keys: Optional[PushKeys] = field(default=None, repr=False)
    tell_computer: bool = False


def phone_request(
    secret: Optional[bytes], phone_uid: bytes
) -> Tuple[Optional[X25519PrivateKey], Dict[str, Any]]:
    """The phone's fields for a pair request, and its new key pair.

    The app always sends its ``phone_uid`` (CONTRACT.md §2.9). A pairing by
    typed code or link has no push secret: no key pair and no push field at
    all (§2.6.6)."""
    if secret is None:
        return None, {"phone_uid": _id_ok(phone_uid).hex()}
    private = X25519PrivateKey.generate()
    return private, pair_request_fields(secret, public_bytes(private), phone_uid)


def computer_pair(secret: Optional[bytes], request: Dict[str, Any]) -> ComputerPairing:
    """The computer's side of every row of CONTRACT.md §2.7's table, in order.

    1. No push secret for this code (typed code; or the QR screen closed or
       its code expired): no key. A request with no push field gets an answer
       with no push field; one with push fields gets the ``NO_PUSH`` answer,
       so the phone, which scanned a QR, says "pair again" and never "update".
    2. A request with no push field at all (a page or app without
       notifications): no key, no push field in the answer, no message.
    3. ``push_contract`` missing or not 3: no key, the ``NO_PUSH`` answer, and
       the version message.
    4. The phone's key, id or proof malformed or not matching the QR: refuse
       the whole pairing with ``PAIR_REFUSED_STATUS`` and ``PAIR_REFUSED``,
       no key, no session, no credential.
    5. Otherwise: make the key pair, derive, and answer with the key and proof.
    Only step 5 (the table's row 9) gives the phone's uid in the result:
    the proof covered it (``ComputerPairing.phone_uid``). The computer keeps the secret
    with its ticket until the ticket's time is up, in every case (§2.6.1)."""
    asked = any(name in request for name in PUSH_FIELDS)
    no_push = {CONTRACT_FIELD: VERSION, "push": NO_PUSH}
    if secret is None:
        return ComputerPairing(NO_PUSH_SET_UP, dict(no_push) if asked else {})
    if not asked:
        return ComputerPairing(NO_PUSH_SET_UP)
    try:
        phone_public = accept_pair_request(secret, request)
    except ContractMismatch:
        return ComputerPairing(NO_PUSH_SET_UP, dict(no_push), MSG_VERSION)
    except E2EError:
        return ComputerPairing(
            REFUSE, dict(PAIR_REFUSED), MSG_REFUSED, status=PAIR_REFUSED_STATUS
        )
    private = X25519PrivateKey.generate()
    computer_public = public_bytes(private)
    keys = derive(
        private,
        phone_public,
        computer_public=computer_public,
        phone_public=phone_public,
        push_secret=secret,
    )
    return ComputerPairing(
        PUSH,
        pair_response_fields(secret, computer_public, phone_public),
        private=private,
        keys=keys,
        phone_uid=_phone_uid_hex(request["phone_uid"]),  # checked by the proof
    )


def phone_pair(
    secret: Optional[bytes],
    private: Optional[X25519PrivateKey],
    response: Dict[str, Any],
    status: int = 200,
) -> PhonePairing:
    """The phone's side of every row of CONTRACT.md §2.7's table, in order.

    0. The status, before any field: ``PAIR_REFUSED_STATUS`` with
       ``PAIR_REFUSED`` is a refused pairing (row 7); any other status but
       200 is a pairing that failed for another reason (T-151's). Either way
       nothing is paired.
    1. No push secret (typed code): every push field in the response is
       ignored; no push and no message.
    2. ``push_contract`` missing or not 3: no push, the version message; and
       if the response carries a push key, the computer made one, so tell it
       "no push" (``tell_computer``).
    3. ``push`` is ``NO_PUSH``: no push, "pair again" (the computer did not
       get this phone's version or holds no secret for the code). It wins
       over any key beside it, and a key beside it means the computer may
       have made one, so the phone tells it "no push" then.
    4. The computer's key or proof missing, malformed or not matching the
       QR: refuse the whole pairing (the computer may list the phone).
    5. Otherwise: derive the pairing's keys.
    In every case the phone deletes the push secret now, and in every case
    but 5 the key pair it made."""
    if status != 200:
        refused = status == PAIR_REFUSED_STATUS and response == PAIR_REFUSED
        return PhonePairing(REFUSE, MSG_REFUSED if refused else None)
    if secret is None or private is None:
        return PhonePairing(NO_PUSH_SET_UP)
    phone_public = public_bytes(private)
    made_key = "push_public_key" in response  # the computer may hold a key
    try:
        check_contract(response.get(CONTRACT_FIELD))
    except ContractMismatch:
        return PhonePairing(NO_PUSH_SET_UP, MSG_VERSION, tell_computer=made_key)
    if response.get("push") == NO_PUSH:
        return PhonePairing(NO_PUSH_SET_UP, MSG_NOT_SET_UP, tell_computer=made_key)
    try:
        computer_public = accept_pair_response(secret, phone_public, response)
    except E2EError:
        return PhonePairing(REFUSE, MSG_REFUSED_PHONE)
    keys = derive(
        private,
        computer_public,
        computer_public=computer_public,
        phone_public=phone_public,
        push_secret=secret,
    )
    return PhonePairing(PUSH, keys=keys)


def phone_first_launch(keychain: Dict[str, Any]) -> Dict[str, Any]:
    """A launch that finds no app-group state (a new install, or a reinstall:
    iOS keeps Keychain items but deletes the app group). The phone deletes
    every push key and pairing left in the Keychain and starts clean, but
    keeps its id (made now if there is none), so its next pairing with a
    computer replaces the old one there (CONTRACT.md §2.9). Returns what the
    Keychain holds afterwards."""
    phone_uid = keychain.get("phone_uid")
    if not isinstance(phone_uid, bytes) or len(phone_uid) != PHONE_UID_LEN:
        phone_uid = new_phone_uid()
    return {"phone_uid": phone_uid}


# --- padding ------------------------------------------------------------------


def pad(plain: bytes, sizes: Tuple[int, ...]) -> bytes:
    need = LEN_PREFIX + len(plain)
    for size in sizes:
        if need <= size:
            return len(plain).to_bytes(2, "big") + plain + bytes(size - need)
    raise E2EError(f"payload too large: {need} bytes, at most {sizes[-1]}")


def unpad(padded: bytes) -> bytes:
    if len(padded) < LEN_PREFIX:
        raise E2EError("bad padding")
    n = int.from_bytes(padded[:LEN_PREFIX], "big")
    if LEN_PREFIX + n > len(padded) or any(padded[LEN_PREFIX + n :]):
        raise E2EError("bad padding")
    return padded[LEN_PREFIX : LEN_PREFIX + n]


# --- seal / open --------------------------------------------------------------


def seal(
    keys: PushKeys,
    aad: bytes,
    message: Dict[str, Any],
    sizes: Tuple[int, ...],
    *,
    nonce: Optional[bytes] = None,
) -> str:
    """Lock ``message`` (a JSON object) for the phone; returns base64 text."""
    plain = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode()
    padded = pad(plain, sizes)
    nonce = os.urandom(NONCE_LEN) if nonce is None else nonce
    if len(nonce) != NONCE_LEN:
        raise E2EError("nonce is 12 bytes")
    sealed = AESGCM(keys.aead_key).encrypt(nonce, padded, aad)
    return base64.b64encode(VERSION_BYTE + nonce + sealed).decode("ascii")


def decode_blob(text: Any) -> Optional[bytes]:
    """Strict standard base64 to bytes, or None."""
    if not isinstance(text, str) or not text.isascii():
        return None
    try:
        return base64.b64decode(text.encode("ascii"), validate=True)
    except (binascii.Error, ValueError):
        return None


def blob_shape_ok(text: Any, sizes: Tuple[int, ...]) -> bool:
    """The only check the relay makes on a blob: base64, version, one of ``sizes``.

    It cannot tell what is inside; it can tell that the sender padded it.
    """
    raw = decode_blob(text)
    if raw is None or raw[:1] != VERSION_BYTE:
        return False
    return (len(raw) - OVERHEAD) in sizes


def open_sealed(keys: PushKeys, aad: bytes, text: str) -> Dict[str, Any]:
    """Unlock a blob (the phone's side). Raises E2EError on any fault."""
    raw = decode_blob(text)
    if raw is None or raw[:1] != VERSION_BYTE or len(raw) < OVERHEAD + LEN_PREFIX:
        raise E2EError("not a sealed blob")
    nonce, sealed = raw[1 : 1 + NONCE_LEN], raw[1 + NONCE_LEN :]
    try:
        padded = AESGCM(keys.aead_key).decrypt(nonce, sealed, aad)
    except InvalidTag as exc:
        raise E2EError("cannot open: wrong key or the blob was changed") from exc
    try:
        message = json.loads(unpad(padded).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise E2EError("not a JSON message") from exc
    if not isinstance(message, dict):
        raise E2EError("not a JSON object")
    return message


# --- messages -----------------------------------------------------------------


def new_message(
    body: Dict[str, Any], *, ttl: int, now: Optional[float] = None
) -> Dict[str, Any]:
    """Wrap ``body`` with the fields every message carries (CONTRACT.md §3.3)."""
    t = int(time.time() if now is None else now)
    return {"v": VERSION, "mid": os.urandom(16).hex(), "iat": t, "exp": t + ttl, **body}


def _check_common(message: Dict[str, Any], now: int, *, fresh: bool) -> None:
    """``v``, the types of ``mid``/``iat``/``exp``, and (if ``fresh``) the times."""
    if message.get("v") != VERSION:
        raise E2EError("unknown version")
    mid, iat, exp = message.get("mid"), message.get("iat"), message.get("exp")
    if not isinstance(mid, str) or not isinstance(iat, int) or not isinstance(exp, int):
        raise E2EError("missing mid, iat or exp")
    if iat > now + CLOCK_SKEW:
        raise E2EError("from the future")
    if fresh and exp < now:
        raise E2EError("expired")


@dataclass
class PhoneInbox:
    """The checks a phone makes after opening a notification (reference for T-157).

    Refuses a message that is expired, from the future, of another kind than
    the push said, or already seen (a replay by anyone on the way).

    ``seen`` is storage, not process memory: a notification service extension
    starts afresh for each push, so on a phone it lives in the app group shared
    by the app and its extensions (CONTRACT.md §3.4).
    """

    keys: PushKeys
    clock: Callable[[], float] = time.time
    seen: Dict[str, int] = field(default_factory=dict)

    def _accept(self, message: Dict[str, Any]) -> Dict[str, Any]:
        now = int(self.clock())
        for stale in [m for m, exp in self.seen.items() if exp < now]:
            del self.seen[stale]
        _check_common(message, now, fresh=True)
        if message["mid"] in self.seen:
            raise E2EError("seen before")
        self.seen[message["mid"]] = message["exp"]
        return message

    def open_notify(self, kind: str, blob: str) -> Dict[str, Any]:
        message = open_sealed(self.keys, aad_notify(kind), blob)
        if message.get("kind") != kind:
            raise E2EError("kind does not match the push")
        return self._accept(message)


@dataclass
class ActivityView:
    """What a phone draws for a Live Activity (reference for T-158).

    The widget opens ``attributes.c`` and ``content-state.c`` on every redraw,
    so a seen-id rule cannot work; order does instead. Each state carries the
    activity id (also in its AAD), the event and a counter ``seq`` that the
    computer raises by one for every state of that activity. ``draw`` returns
    the state to show: the one with the highest ``seq`` this phone has opened
    for the activity, and once an ``end`` has been opened, that end.

    ``memory`` maps an activity id to ``{"seq", "exp", "state"}`` of the newest
    state opened. On a phone it lives in the app group, so the widget's and the
    app's processes share it (CONTRACT.md §3.4). An entry is dropped once its
    newest state has expired: every older state of that activity has expired
    by then too, because the computer gives each state the same lifetime.
    """

    keys: PushKeys
    clock: Callable[[], float] = time.time
    memory: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def prune(self) -> None:
        now = int(self.clock())
        for aid in [a for a, m in self.memory.items() if m["exp"] < now]:
            del self.memory[aid]

    def known(self, activity_id: str) -> bool:
        """The app ends at once a push-started activity whose id is known: it is
        a replay of a start this phone has already shown."""
        return activity_id in self.memory

    def ended(self, activity_id: str) -> bool:
        entry = self.memory.get(activity_id)
        return bool(entry) and entry["state"].get("event") == "end"

    def draw(self, attributes_blob: str, state_blob: str) -> Dict[str, Any]:
        now = int(self.clock())
        self.prune()
        attrs = open_sealed(self.keys, AAD_ACTIVITY_ATTRIBUTES, attributes_blob)
        aid = attrs.get("aid")
        if not isinstance(aid, str) or not ACTIVITY_ID.fullmatch(aid):
            raise E2EError("attributes carry no activity id")
        known = self.memory.get(aid)
        # The attributes' own lifetime counts when the activity first shows;
        # after that they are static and only the states' lifetimes matter.
        _check_common(attrs, now, fresh=known is None)
        state = open_sealed(self.keys, aad_activity_state(aid), state_blob)
        _check_common(state, now, fresh=False)
        if state.get("aid") != aid:
            raise E2EError("state and attributes are for different activities")
        if state.get("event") not in ACTIVITY_EVENTS:
            raise E2EError("unknown event")
        seq = state.get("seq")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
            raise E2EError("missing seq")
        if known is not None and (
            seq <= known["seq"] or known["state"].get("event") == "end"
        ):
            return known["state"]  # older, the same, or after the end: show newest
        if state["exp"] < now:
            raise E2EError("expired")
        self.memory[aid] = {"seq": seq, "exp": state["exp"], "state": state}
        return state
