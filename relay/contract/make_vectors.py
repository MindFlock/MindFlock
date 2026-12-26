"""Write relay/contract/vectors.toml: fixed inputs and outputs of the push crypto.

For the phone (CryptoKit) and the computer to check that they agree with
``mindflock_relay/e2e.py`` byte for byte. The private keys are not secrets:
each is SHA-256 of a public label below, so anyone can rebuild them, and they
must never be used outside tests.

    cd relay && python contract/make_vectors.py      # rewrite vectors.toml
``tests/unit/relay/test_e2e.py`` fails if the committed file differs, and
recomputes every value without ``e2e.py`` (plain ``hmac``/``hashlib`` and the
``cryptography`` primitives).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
)  # noqa: E402

from mindflock_relay import e2e  # noqa: E402


def _seed(label: str) -> bytes:
    return hashlib.sha256(label.encode()).digest()


def build() -> dict:
    labels = {
        "computer": "mindflock-push test vector: computer private key",
        "phone": "mindflock-push test vector: phone private key",
        "nonce": "mindflock-push test vector: nonce",
        "activity_nonce": "mindflock-push test vector: activity nonce",
        "push_secret": "mindflock-push test vector: QR push secret",  # pragma: allowlist secret
        "attributes_nonce": "mindflock-push test vector: attributes nonce",
        "phone_uid": "mindflock-push test vector: phone uid",
    }
    c_priv = X25519PrivateKey.from_private_bytes(_seed(labels["computer"]))
    p_priv = X25519PrivateKey.from_private_bytes(_seed(labels["phone"]))
    c_pub, p_pub = e2e.public_bytes(c_priv), e2e.public_bytes(p_priv)
    secret = _seed(labels["push_secret"])
    phone_uid = _seed(labels["phone_uid"])[: e2e.PHONE_UID_LEN]
    keys = e2e.derive(
        c_priv, p_pub, computer_public=c_pub, phone_public=p_pub, push_secret=secret
    )
    kind = "k-permission"
    message = {
        "v": e2e.VERSION,
        "mid": "00112233445566778899aabbccddeeff",  # pragma: allowlist secret
        "iat": 1767225600,
        "exp": 1767312000,
        "kind": kind,
        "card": {"id": "c_example", "headline": "Example headline"},
    }
    nonce = _seed(labels["nonce"])[: e2e.NONCE_LEN]
    blob = e2e.seal(keys, e2e.aad_notify(kind), message, e2e.NOTIFY_SIZES, nonce=nonce)
    aid = "0123456789abcdef0123456789abcdef"  # pragma: allowlist secret
    state = {
        "v": e2e.VERSION,
        "mid": "ffeeddccbbaa99887766554433221100",  # pragma: allowlist secret
        "iat": 1767225600,
        "exp": 1767254400,
        "aid": aid,
        "event": "update",
        "seq": 1,
        "state": {"step": "Example step"},
    }
    la_nonce = _seed(labels["activity_nonce"])[: e2e.NONCE_LEN]
    la_blob = e2e.seal(
        keys,
        e2e.aad_activity_state(aid),
        state,
        e2e.ACTIVITY_SIZES,
        nonce=la_nonce,
    )
    attributes = {
        "v": e2e.VERSION,
        "mid": "0f1e2d3c4b5a69788796a5b4c3d2e1f0",  # pragma: allowlist secret
        "iat": 1767225600,
        "exp": 1767254400,
        "aid": aid,
        "title": "Example session",
    }
    attrs_nonce = _seed(labels["attributes_nonce"])[: e2e.NONCE_LEN]
    attrs_blob = e2e.seal(
        keys,
        e2e.AAD_ACTIVITY_ATTRIBUTES,
        attributes,
        e2e.ACTIVITY_SIZES,
        nonce=attrs_nonce,
    )
    return {
        "about": "Test vectors for CONTRACT.md sections 2-3. Private keys and the push secret are SHA-256 of the labels; test use only.",
        "contract_version": e2e.VERSION,
        "labels": labels,
        "computer_private_hex": _seed(labels["computer"]).hex(),
        "computer_public_hex": c_pub.hex(),
        "phone_private_hex": _seed(labels["phone"]).hex(),
        "phone_public_hex": p_pub.hex(),
        "shared_secret_hex": c_priv.exchange(
            X25519PrivateKey.from_private_bytes(_seed(labels["phone"])).public_key()
        ).hex(),
        "hkdf_salt_ascii": e2e.SALT.decode(),
        "hkdf_info_aead_hex": (e2e.LABEL_AEAD + c_pub + p_pub + secret).hex(),
        "aead_key_hex": keys.aead_key.hex(),
        "sender_token_hex": keys.sender_token,
        "sender_token_sha256_hex": e2e.token_hash(keys.sender_token).hex(),
        "kind": kind,
        "aad_ascii": e2e.aad_notify(kind).decode(),
        "message_json": json.dumps(message, separators=(",", ":"), ensure_ascii=False),
        "padded_size": 256,
        "nonce_hex": nonce.hex(),
        "blob_base64": blob,
        "activity_id": aid,
        "activity_state_aad_ascii": e2e.aad_activity_state(aid).decode(),
        "activity_state_json": json.dumps(
            state, separators=(",", ":"), ensure_ascii=False
        ),
        "activity_state_padded_size": 256,
        "activity_nonce_hex": la_nonce.hex(),
        "activity_state_blob_base64": la_blob,
        # A Live Activity's attributes (CONTRACT.md §3.2, §3.3): the second blob
        # of a start push, the one the state's activity id comes from.
        "activity_attributes_aad_ascii": e2e.AAD_ACTIVITY_ATTRIBUTES.decode(),
        "activity_attributes_json": json.dumps(
            attributes, separators=(",", ":"), ensure_ascii=False
        ),
        "activity_attributes_padded_size": 256,
        "activity_attributes_nonce_hex": attrs_nonce.hex(),
        "activity_attributes_blob_base64": attrs_blob,
        "push_secret_hex": secret.hex(),
        "phone_uid_hex": phone_uid.hex(),
        "phone_key_proof_hex": e2e.phone_key_proof(secret, p_pub, phone_uid).hex(),
        "computer_key_proof_hex": e2e.computer_key_proof(secret, c_pub, p_pub).hex(),
        # The push fields of the pair request and response (CONTRACT.md §2.7).
        "pair_request_push_json": json.dumps(
            e2e.pair_request_fields(secret, p_pub, phone_uid), separators=(",", ":")
        ),
        "pair_response_push_json": json.dumps(
            e2e.pair_response_fields(secret, c_pub, p_pub), separators=(",", ":")
        ),
    }


def to_toml(data: dict) -> str:
    """A flat TOML file; every value line carries the secret-scan allowlist
    comment, since hex and base64 test values look like secrets to it."""
    lines = [("# " + line).rstrip() for line in __doc__.strip().splitlines()] + [""]
    for key, value in data.items():
        if isinstance(value, dict):
            continue
        lines.append(f"{key} = {json.dumps(value)}  # pragma: allowlist secret")
    for key, value in data.items():
        if isinstance(value, dict):
            lines += ["", f"[{key}]"]
            lines += [
                f"{k} = {json.dumps(v)}  # pragma: allowlist secret"
                for k, v in value.items()
            ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    (HERE / "vectors.toml").write_text(to_toml(build()))
    print("wrote", HERE / "vectors.toml")
