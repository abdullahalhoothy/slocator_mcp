"""Contract tests for the encryption shared with backend2."""

from __future__ import annotations

import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from slocator_mcp.backend.crypto import (
    decrypt_payload,
    derive_encryption_key,
    is_envelope,
)

# Produced by backend2/encryption.py: derive_encryption_key("test-token").hex()
BACKEND2_KEY_VECTOR = "9987adaaf814b0b1d86831d9892e18e6e16b34f786f25cd111455dd8cbf2d29c"


def _encrypt_like_backend2(key: bytes, value: object) -> dict[str, str]:
    nonce = os.urandom(12)
    plaintext = json.dumps(value).encode("utf-8")
    sealed = AESGCM(key).encrypt(nonce, plaintext, None)
    return {
        "iv": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(sealed[:-16]).decode(),
        "tag": base64.b64encode(sealed[-16:]).decode(),
    }


def test_key_derivation_matches_backend2() -> None:
    assert derive_encryption_key("test-token").hex() == BACKEND2_KEY_VECTOR


def test_decrypts_data_envelope_and_keeps_siblings() -> None:
    token = "test-token"
    envelope = _encrypt_like_backend2(derive_encryption_key(token), {"population": 42})

    result = decrypt_payload(token, {"message": "ok", "data": envelope})

    assert result == {"message": "ok", "data": {"population": 42}}


def test_decrypts_top_level_envelope() -> None:
    token = "test-token"
    envelope = _encrypt_like_backend2(derive_encryption_key(token), {"a": 1})

    assert decrypt_payload(token, envelope) == {"a": 1}


def test_leaves_plain_payload_untouched() -> None:
    payload = {"message": "ok", "data": {"population": 42}}

    assert decrypt_payload("token", payload) is payload


def test_envelope_detection_requires_all_string_parts() -> None:
    assert is_envelope({"iv": "a", "ciphertext": "b", "tag": "c"})
    assert not is_envelope({"iv": "a", "ciphertext": "b"})
    assert not is_envelope({"iv": 1, "ciphertext": "b", "tag": "c"})
    assert not is_envelope("not-a-dict")
