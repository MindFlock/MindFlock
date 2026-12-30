"""The computer's half of the push relay's crypto (``relay/CONTRACT.md`` §2, §3).

The relay package (``relay/mindflock_relay``) is not shipped with the app, so
what this computer needs of its ``e2e.py`` is written here again, byte for
byte: ``tests/unit/test_push_e2e.py`` checks every value against
``relay/contract/vectors.toml`` and against the reference in both directions
(a pairing and a note made here open there, and the other way round).

Contract version 3. Nothing here keeps a key: the caller stores what a
pairing yields (:mod:`backend.web.core.push_pairs`). No function logs, and no
error message holds a key, a secret or a plaintext.

Key agreement, once per pairing (§2)::

    shared   = X25519(own private key, other side's public key)   never all zero
    info     = label || computer_public || phone_public || push_secret
    aead_key = HKDF-SHA256(shared, salt=b"mindflock-push/v1", info(b"c2p aead key"), 32)
    sender   = HKDF-SHA256(shared, salt, info(b"relay sender token"), 32) as 64 hex

Both public keys are bound to the QR's push secret (§2.6):

    phone proof    = HMAC-SHA256(secret, b"mindflock-push/v2|phone key|" || phone_pub || phone_uid)
    computer proof = HMAC-SHA256(secret, b"mindflock-push/v2|computer key|" || computer_pub || phone_pub)

A sealed blob (§3.1), sent as standard base64 with padding::

    0x01 || nonce (12) || AES-256-GCM(aead_key, nonce, padded, aad) || tag (16)
    padded = uint16 BE length || JSON (UTF-8) || zeros, exactly one allowed size

:func:`computer_pair` is §2.7's table for the computer, in its order: no push
secret for the code, no push field in the request, the version, the phone's
key proof.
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
from typing import Any, Dict, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

#: The contract version: ``v`` in every message, ``push_contract`` in pairing.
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
KEY_LEN = 32
PUSH_SECRET_LEN = 32
PHONE_UID_LEN = 16

#: Padded plaintext sizes: a notification any of four, a Live Activity blob
#: at most 1024 (a start push carries two blobs under Apple's 4096 bytes).
NOTIFY_SIZES: Tuple[int, ...] = (256, 512, 1024, 2048)
ACTIVITY_SIZES: Tuple[int, ...] = (256, 512, 1024)

#: Lifetimes (``exp`` - ``iat``): a card a day, a Live Activity state 8 hours.
NOTIFY_TTL = 86400
ACTIVITY_TTL = 8 * 3600

#: The relay's card kinds (§4.3): eleven alerts and the background ``clear``.
KINDS = (
    "k-permission",
    "k-question",
    "k-review",
    "k-paused",
    "k-stop",
    "k-failed",
    "k-plan",
    "k-ship",
    "k-followup",
    "k-account",
    "k-move",
    "k-finish",
    "clear",
)


class E2EError(ValueError):
    """A key, proof or blob failed a check. The message never holds a key,
    a secret or plaintext."""


class ContractMismatch(E2EError):
    """The phone speaks another contract version: pair without push (§2.7)."""


# --- AAD (§3.2) ------------------------------------------------------------------

AAD_PREFIX = b"mindflock-push/v2|"
AAD_ACTIVITY_ATTRIBUTES = AAD_PREFIX + b"activity-attributes"
ACTIVITY_ID = re.compile(r"[0-9a-f]{32}")


def aad_notify(kind: str) -> bytes:
    """AAD of a notification (alert or ``clear``) of card kind ``kind``."""
    return AAD_PREFIX + b"notify|" + kind.encode("ascii")


def aad_activity_state(activity_id: str) -> bytes:
    """AAD of one Live Activity's state: names the activity."""
    return AAD_PREFIX + b"activity-state|" + activity_id.encode("ascii")


# --- keys (§2.1-§2.5) -------------------------------------------------------------


@dataclass(frozen=True)
class PushKeys:
    """What one pairing yields on both ends. Never shown by ``repr``."""

    aead_key: bytes = field(repr=False)
    sender_token: str = field(repr=False)  # 64 lowercase hex characters


def new_private() -> X25519PrivateKey:
    return X25519PrivateKey.generate()


def private_from_bytes(raw: bytes) -> X25519PrivateKey:
    if not isinstance(raw, bytes) or len(raw) != KEY_LEN:
        raise E2EError("a private key is 32 raw bytes")
    return X25519PrivateKey.from_private_bytes(raw)


def private_bytes(private: X25519PrivateKey) -> bytes:
    return private.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )


def public_bytes(private: X25519PrivateKey) -> bytes:
    return private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )


def _hkdf(shared: bytes, label: bytes, cpub: bytes, ppub: bytes, secret: bytes):
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=SALT,
        info=label + cpub + ppub + secret,
    ).derive(shared)


def derive(
    own_private: X25519PrivateKey,
    peer_public: bytes,
    *,
    computer_public: bytes,
    phone_public: bytes,
    push_secret: bytes,
) -> PushKeys:
    """The pairing's lock key and sender token (§2.4, §2.5). Refuses an
    all-zero shared secret (a low-order key) and keys that are not this
    pairing's."""
    if any(
        not isinstance(k, bytes) or len(k) != KEY_LEN
        for k in (peer_public, computer_public, phone_public)
    ):
        raise E2EError("public keys are 32 raw bytes")
    if not isinstance(push_secret, bytes) or len(push_secret) != PUSH_SECRET_LEN:
        raise E2EError("the push secret is 32 bytes")
    own_pub = public_bytes(own_private)
    pair = (computer_public, phone_public)
    if own_pub not in pair or peer_public not in pair:
        raise E2EError("the keys given are not this pairing's")
    try:
        shared = own_private.exchange(X25519PublicKey.from_public_bytes(peer_public))
    except ValueError as exc:  # cryptography refuses an all-zero result itself
        raise E2EError("key agreement failed") from exc
    if hmac.compare_digest(shared, bytes(KEY_LEN)):
        raise E2EError("key agreement failed")
    args = (computer_public, phone_public, push_secret)
    return PushKeys(
        aead_key=_hkdf(shared, LABEL_AEAD, *args),
        sender_token=_hkdf(shared, LABEL_SENDER, *args).hex(),
    )


def token_hash(sender_token: str) -> bytes:
    """SHA-256 of the sender token's 32 bytes: what the relay stores."""
    return hashlib.sha256(bytes.fromhex(sender_token)).digest()


def push_id(sender_token: str) -> str:
    """The pairing's push id (§4.7): the first 16 hex of :func:`token_hash`."""
    return token_hash(sender_token).hex()[:16]


# --- proofs (§2.6) ----------------------------------------------------------------

LABEL_PHONE_KEY = AAD_PREFIX + b"phone key|"
LABEL_COMPUTER_KEY = AAD_PREFIX + b"computer key|"


def _mac(secret: bytes, data: bytes) -> bytes:
    if not isinstance(secret, bytes) or len(secret) != PUSH_SECRET_LEN:
        raise E2EError("the push secret is 32 bytes")
    return hmac.new(secret, data, hashlib.sha256).digest()


def _uid_ok(phone_uid: bytes) -> bytes:
    if not isinstance(phone_uid, bytes) or len(phone_uid) != PHONE_UID_LEN:
        raise E2EError("the phone uid is 16 bytes")
    return phone_uid


def phone_key_proof(secret: bytes, phone_public: bytes, phone_uid: bytes) -> bytes:
    """The phone's proof, over its public key and its uid (§2.6.2)."""
    return _mac(secret, LABEL_PHONE_KEY + phone_public + _uid_ok(phone_uid))


def computer_key_proof(
    secret: bytes, computer_public: bytes, phone_public: bytes
) -> bytes:
    """The computer's proof, over its key and the phone key it got (§2.6.4)."""
    return _mac(secret, LABEL_COMPUTER_KEY + computer_public + phone_public)


def check_phone_key(
    secret: bytes, phone_public: bytes, phone_uid: bytes, proof: bytes
) -> None:
    """Raise unless ``proof`` is the phone's proof (constant-time compare)."""
    if not hmac.compare_digest(phone_key_proof(secret, phone_public, phone_uid), proof):
        raise E2EError("the phone's key does not match the QR")


# --- the pair request and answer (§2.2, §2.7) ---------------------------------------

CONTRACT_FIELD = "push_contract"
NO_PUSH = "none"
#: Any of these in a pair request means it asks for push (``phone_uid``
#: alone does not: every app sends it, with or without push).
PUSH_FIELDS = ("push_public_key", "push_key_proof", CONTRACT_FIELD, "push")
PAIR_REFUSED_STATUS = 403
PAIR_REFUSED = {"error": "pair_refused"}

#: The computer's outcomes of one pair request.
PUSH, NO_PUSH_SET_UP, REFUSE = "push", "no_push", "refuse"

#: What the computer tells the person (§2.7), in the app's voice.
MSG_VERSION = (
    "This phone and this computer use different versions of MindFlock's "
    "notification code. Update the older one, then pair again to get "
    "notifications."
)

_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX32 = re.compile(r"[0-9a-f]{32}")


def check_contract(theirs: Any) -> None:
    """Raise :class:`ContractMismatch` unless ``theirs`` is the JSON number 3
    (a missing field is version 2; ``true`` and ``3.0`` are not 3)."""
    if type(theirs) is not int or theirs != VERSION:
        raise ContractMismatch("the other end speaks another contract version")


def _key_hex(value: Any, what: str) -> bytes:
    if not isinstance(value, str) or not _HEX64.fullmatch(value):
        raise E2EError("%s is not 64 lowercase hex characters" % what)
    return bytes.fromhex(value)


def phone_uid_bytes(value: Any) -> bytes:
    """``phone_uid`` as its 16 bytes; raises unless 32 lowercase hex."""
    if not isinstance(value, str) or not _HEX32.fullmatch(value):
        raise E2EError("phone_uid is not 32 lowercase hex characters")
    return bytes.fromhex(value)


def accept_pair_request(secret: bytes, fields: Dict[str, Any]) -> bytes:
    """The version, then the phone's key, uid and proof against the QR.
    Returns the phone's public key. :class:`ContractMismatch`: pair without
    push; any other :class:`E2EError`: refuse the whole pairing."""
    check_contract(fields.get(CONTRACT_FIELD))
    phone_public = _key_hex(fields.get("push_public_key"), "push_public_key")
    uid = phone_uid_bytes(fields.get("phone_uid"))
    proof = _key_hex(fields.get("push_key_proof"), "push_key_proof")
    check_phone_key(secret, phone_public, uid, proof)
    return phone_public


def pair_response_fields(
    secret: bytes, computer_public: bytes, phone_public: bytes
) -> Dict[str, Any]:
    """The push fields of a pair answer with push (row 9)."""
    return {
        "push_public_key": computer_public.hex(),
        "push_key_proof": computer_key_proof(
            secret, computer_public, phone_public
        ).hex(),
        CONTRACT_FIELD: VERSION,
    }


def no_push_answer() -> Dict[str, Any]:
    """Exactly the push fields of a pair answer with no push on purpose."""
    return {CONTRACT_FIELD: VERSION, "push": NO_PUSH}


@dataclass(frozen=True)
class ComputerPairing:
    """The computer's decision on one pair request.

    ``outcome``: :data:`PUSH`, :data:`NO_PUSH_SET_UP` or :data:`REFUSE`.
    ``answer``: the push fields of the pair answer (empty: none at all), or
    for :data:`REFUSE` the whole 403 body. ``message``: what to tell the
    person on the computer (the version message), or None. ``private``,
    ``keys`` and ``phone_uid`` exist only for :data:`PUSH` (row 9): only
    there was the uid covered by a checked proof, so only there may it
    replace another pairing (§2.9)."""

    outcome: str
    answer: Dict[str, Any] = field(default_factory=dict)
    message: Optional[str] = None
    private: Optional[X25519PrivateKey] = field(default=None, repr=False)
    keys: Optional[PushKeys] = field(default=None, repr=False)
    status: int = 200
    phone_uid: Optional[bytes] = field(default=None, repr=False)


def asks_push(request: Dict[str, Any]) -> bool:
    return any(name in request for name in PUSH_FIELDS)


def computer_pair(secret: Optional[bytes], request: Dict[str, Any]) -> ComputerPairing:
    """§2.7's table for the computer, in its order.

    1. No push secret for this code: no key; a request with push fields gets
       the no-push answer, one without gets none (rows 1, 2).
    2. No push field in the request: no key, no push field (row 3).
    3. ``push_contract`` missing or not 3: no key, the no-push answer and the
       version message (rows 4, 6).
    4. The phone's key, uid or proof missing, malformed or not matching the
       QR: refuse the whole pairing, 403 ``{"error": "pair_refused"}`` (row 7).
    5. Otherwise make the key pair, derive, answer with push (row 9)."""
    asked = asks_push(request)
    if secret is None:
        return ComputerPairing(NO_PUSH_SET_UP, no_push_answer() if asked else {})
    if not asked:
        return ComputerPairing(NO_PUSH_SET_UP)
    try:
        phone_public = accept_pair_request(secret, request)
    except ContractMismatch:
        return ComputerPairing(NO_PUSH_SET_UP, no_push_answer(), MSG_VERSION)
    except E2EError:
        return ComputerPairing(REFUSE, dict(PAIR_REFUSED), status=PAIR_REFUSED_STATUS)
    private = new_private()
    computer_public = public_bytes(private)
    try:
        keys = derive(
            private,
            phone_public,
            computer_public=computer_public,
            phone_public=phone_public,
            push_secret=secret,
        )
    except E2EError:  # a low-order phone key: its proof matched, the key is bad
        return ComputerPairing(REFUSE, dict(PAIR_REFUSED), status=PAIR_REFUSED_STATUS)
    return ComputerPairing(
        PUSH,
        pair_response_fields(secret, computer_public, phone_public),
        private=private,
        keys=keys,
        phone_uid=phone_uid_bytes(request["phone_uid"]),
    )


# --- padding and sealing (§3.1) -----------------------------------------------------


def pad(plain: bytes, sizes: Tuple[int, ...]) -> bytes:
    """``plain`` with its length in front, zero-padded to the smallest size
    that fits. Raises when it fits none: the caller shortens the message."""
    need = LEN_PREFIX + len(plain)
    for size in sizes:
        if need <= size:
            return len(plain).to_bytes(2, "big") + plain + bytes(size - need)
    raise E2EError("payload too large: %d bytes, at most %d" % (need, sizes[-1]))


def unpad(padded: bytes) -> bytes:
    if len(padded) < LEN_PREFIX:
        raise E2EError("bad padding")
    n = int.from_bytes(padded[:LEN_PREFIX], "big")
    if LEN_PREFIX + n > len(padded) or any(padded[LEN_PREFIX + n :]):
        raise E2EError("bad padding")
    return padded[LEN_PREFIX : LEN_PREFIX + n]


def encode_message(message: Dict[str, Any]) -> bytes:
    """The JSON bytes a message is sealed as (compact, UTF-8 as is)."""
    return json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode()


def seal(
    keys: PushKeys,
    aad: bytes,
    message: Dict[str, Any],
    sizes: Tuple[int, ...],
    *,
    nonce: Optional[bytes] = None,
) -> str:
    """Lock ``message`` for the phone; base64 text. ``nonce`` only for test
    vectors: a fresh random one is made otherwise, every time."""
    padded = pad(encode_message(message), sizes)
    nonce = os.urandom(NONCE_LEN) if nonce is None else nonce
    if len(nonce) != NONCE_LEN:
        raise E2EError("nonce is 12 bytes")
    sealed = AESGCM(keys.aead_key).encrypt(nonce, padded, aad)
    return base64.b64encode(VERSION_BYTE + nonce + sealed).decode("ascii")


def open_sealed(keys: PushKeys, aad: bytes, text: Any) -> Dict[str, Any]:
    """Unlock a blob (what the phone does; here for tests and checks)."""
    raw = None
    if isinstance(text, str) and text.isascii():
        try:
            raw = base64.b64decode(text.encode("ascii"), validate=True)
        except (binascii.Error, ValueError):
            raw = None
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


# --- the message envelope (§3.3) ----------------------------------------------------


def new_message(
    body: Dict[str, Any], *, ttl: int, now: Optional[float] = None
) -> Dict[str, Any]:
    """``body`` with ``v``, a random ``mid``, ``iat`` and ``exp`` in front."""
    t = int(time.time() if now is None else now)
    return {"v": VERSION, "mid": os.urandom(16).hex(), "iat": t, "exp": t + ttl, **body}


def new_activity_id() -> str:
    """A Live Activity's id: 16 random bytes as 32 hex, never from a name."""
    return os.urandom(16).hex()
