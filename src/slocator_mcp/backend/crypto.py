"""AES-256-GCM decryption of backend2 response envelopes.

backend2 encrypts the ``data`` field of selected responses with a key derived
from the caller's bearer token. Because this server mints and holds that token,
it can derive the same key and hand plaintext to the model.

The derivation must stay byte-identical to ``backend2/encryption.py``.
``tests/test_crypto.py`` pins a key vector produced by that implementation, so a
change to the info tag or hash on either side fails the build.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_ENCRYPTION_INFO = b"slocator-data-encryption-v1"
_ENVELOPE_KEYS = frozenset({"iv", "ciphertext", "tag"})


def derive_encryption_key(bearer_token: str) -> bytes:
    return HKDF(algorithm=SHA256(), length=32, salt=None, info=_ENCRYPTION_INFO).derive(
        bearer_token.encode("utf-8")
    )


def is_envelope(value: Any) -> bool:
    """True when *value* looks like an encrypted payload.

    Detection is structural rather than route-based, so newly encrypted
    endpoints keep working without a change here.
    """
    if not isinstance(value, dict) or not _ENVELOPE_KEYS.issubset(value):
        return False
    return all(isinstance(value[key], str) for key in _ENVELOPE_KEYS)


def decrypt_envelope(bearer_token: str, envelope: dict[str, str]) -> Any:
    nonce = base64.b64decode(envelope["iv"])
    ciphertext = base64.b64decode(envelope["ciphertext"])
    tag = base64.b64decode(envelope["tag"])
    aesgcm = AESGCM(derive_encryption_key(bearer_token))
    plaintext = aesgcm.decrypt(nonce, ciphertext + tag, None)
    return json.loads(plaintext.decode("utf-8"))


def decrypt_payload(bearer_token: str, payload: Any) -> Any:
    """Decrypt an envelope in ``data`` (or at the top level) if one is present."""
    if is_envelope(payload):
        return decrypt_envelope(bearer_token, payload)
    if isinstance(payload, dict) and is_envelope(payload.get("data")):
        return {
            **payload,
            "data": decrypt_envelope(bearer_token, payload["data"]),
        }
    return payload
