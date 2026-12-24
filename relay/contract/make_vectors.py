"""Write relay/contract/vectors.toml: fixed inputs and outputs of the push crypto.

For the phone (CryptoKit) and the computer to check that they agree with
``mindflock_relay/e2e.py`` byte for byte. The private keys are not secrets:
each is SHA-256 of a public label below, so anyone can rebuild them, and they
must never be used outside tests.

    cd relay && python contract/make_vectors.py      # rewrite vectors.toml
``tests/unit/relay/test_e2e.py`` fails if the committed file differs.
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
    }
    c_priv = X25519PrivateKey.from_private_bytes(_seed(labels["computer"]))
    p_priv = X25519PrivateKey.from_private_bytes(_seed(labels["phone"]))
    c_pub, p_pub = e2e.public_bytes(c_priv), e2e.public_bytes(p_priv)
    keys = e2e.derive(c_priv, p_pub, computer_public=c_pub, phone_public=p_pub)
    kind = "k-permission"
    message = {
        "v": 1,
        "mid": "00112233445566778899aabbccddeeff",  # pragma: allowlist secret
        "iat": 1767225600,
        "exp": 1767312000,
        "kind": kind,
        "card": {"id": "c_example", "headline": "Example headline"},
    }
    nonce = _seed(labels["nonce"])[: e2e.NONCE_LEN]
    blob = e2e.seal(keys, e2e.aad_notify(kind), message, e2e.NOTIFY_SIZES, nonce=nonce)
    return {
        "about": "Test vectors for CONTRACT.md sections 2-3. Private keys are SHA-256 of the labels; test use only.",
        "labels": labels,
        "computer_private_hex": _seed(labels["computer"]).hex(),
        "computer_public_hex": c_pub.hex(),
        "phone_private_hex": _seed(labels["phone"]).hex(),
        "phone_public_hex": p_pub.hex(),
        "shared_secret_hex": c_priv.exchange(
            X25519PrivateKey.from_private_bytes(_seed(labels["phone"])).public_key()
        ).hex(),
        "hkdf_salt_ascii": e2e.SALT.decode(),
        "aead_key_hex": keys.aead_key.hex(),
        "sender_token_hex": keys.sender_token,
        "sender_token_sha256_hex": e2e.token_hash(keys.sender_token).hex(),
        "kind": kind,
        "aad_ascii": e2e.aad_notify(kind).decode(),
        "message_json": json.dumps(message, separators=(",", ":"), ensure_ascii=False),
        "padded_size": 256,
        "nonce_hex": nonce.hex(),
        "blob_base64": blob,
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
            lines += [f"{k} = {json.dumps(v)}" for k, v in value.items()]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    (HERE / "vectors.toml").write_text(to_toml(build()))
    print("wrote", HERE / "vectors.toml")
