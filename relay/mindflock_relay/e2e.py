"""End-to-end encryption between a computer and a phone (CONTRACT.md §2, §3).

This module is the reference for both ends. The relay itself never calls
``seal`` or ``open_sealed`` and never holds a key: it only checks that a blob
has the shape below (``blob_shape_ok``). The computer (T-153) may copy this file
as it is; it needs nothing but the standard library and ``cryptography``.

Key agreement, once per pairing (CONTRACT.md §2):

    shared   = X25519(own private key, other side's public key)
    salt     = b"mindflock-push/v1"
    info     = label || computer_public (32 bytes) || phone_public (32 bytes)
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
one kind or field to another without the phone refusing it.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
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

VERSION = 1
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


class E2EError(ValueError):
    """A blob could not be made or opened. The message never holds plaintext."""


# --- AAD ----------------------------------------------------------------------


def aad_notify(kind: str) -> bytes:
    """AAD for a notification (alert or background) of card kind ``kind``."""
    return b"mindflock-push/v1|notify|" + kind.encode("ascii")


AAD_ACTIVITY_STATE = b"mindflock-push/v1|activity-state"
AAD_ACTIVITY_ATTRIBUTES = b"mindflock-push/v1|activity-attributes"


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


def _hkdf(shared: bytes, label: bytes, computer_pub: bytes, phone_pub: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=SALT,
        info=label + computer_pub + phone_pub,
    ).derive(shared)


def derive(
    own_private: X25519PrivateKey,
    peer_public: bytes,
    *,
    computer_public: bytes,
    phone_public: bytes,
) -> PushKeys:
    """Derive the pairing's keys. Both ends get the same result.

    ``computer_public`` and ``phone_public`` are the two raw 32-byte public keys
    in that fixed order, whichever end is calling.
    """
    if len(peer_public) != 32 or len(computer_public) != 32 or len(phone_public) != 32:
        raise E2EError("public keys are 32 raw bytes")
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
    return PushKeys(
        aead_key=_hkdf(shared, LABEL_AEAD, computer_public, phone_public),
        sender_token=_hkdf(shared, LABEL_SENDER, computer_public, phone_public).hex(),
    )


def token_hash(sender_token: str) -> bytes:
    """What the relay stores for a sender token: SHA-256 of its 32 raw bytes."""
    return hashlib.sha256(bytes.fromhex(sender_token)).digest()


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


@dataclass
class PhoneInbox:
    """The checks a phone makes after opening a blob (reference for T-157/T-158).

    Refuses a message that is expired, from the future, of another kind than
    the push said, or already seen (a replay by anyone on the way).
    """

    keys: PushKeys
    clock: Callable[[], float] = time.time
    seen: Dict[str, int] = field(default_factory=dict)

    def _accept(self, message: Dict[str, Any]) -> Dict[str, Any]:
        now = int(self.clock())
        for stale in [m for m, exp in self.seen.items() if exp < now]:
            del self.seen[stale]
        if message.get("v") != VERSION:
            raise E2EError("unknown version")
        mid, iat, exp = message.get("mid"), message.get("iat"), message.get("exp")
        if (
            not isinstance(mid, str)
            or not isinstance(iat, int)
            or not isinstance(exp, int)
        ):
            raise E2EError("missing mid, iat or exp")
        if iat > now + CLOCK_SKEW:
            raise E2EError("from the future")
        if exp < now:
            raise E2EError("expired")
        if mid in self.seen:
            raise E2EError("seen before")
        self.seen[mid] = exp
        return message

    def open_notify(self, kind: str, blob: str) -> Dict[str, Any]:
        message = open_sealed(self.keys, aad_notify(kind), blob)
        if message.get("kind") != kind:
            raise E2EError("kind does not match the push")
        return self._accept(message)

    def open_activity(self, state_blob: str, attributes_blob: Optional[str] = None):
        state = self._accept(open_sealed(self.keys, AAD_ACTIVITY_STATE, state_blob))
        if attributes_blob is None:
            return state, None
        attrs = open_sealed(self.keys, AAD_ACTIVITY_ATTRIBUTES, attributes_blob)
        if attrs.get("aid") != state.get("aid"):
            raise E2EError("state and attributes are for different activities")
        return state, attrs
