"""Introspection-based token verification.

The verifier is the only place this service decides whether a token is good, so
these cover the three outcomes that matter: active, inactive, and unreachable.
"""

from __future__ import annotations

import time
from unittest.mock import AsyncMock

import pytest

from slocator_mcp.auth.verifier import IntrospectionTokenVerifier

AUTH_URL = "https://auth.example.com"


class _Response:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


@pytest.fixture
def verifier() -> IntrospectionTokenVerifier:
    return IntrospectionTokenVerifier(AUTH_URL)


def _post(verifier: IntrospectionTokenVerifier, result):
    return AsyncMock(return_value=result)


async def test_active_token_is_accepted(verifier) -> None:
    expires = int(time.time()) + 3600
    verifier._http.post = _post(
        verifier,
        _Response(
            200,
            {
                "active": True,
                "sub": "uid-1",
                "scope": "mcp:read",
                "exp": expires,
                "client_id": "slocator",
                "email": "person@example.com",
            },
        ),
    )

    access = await verifier.verify_token("token-1")

    assert access is not None
    assert access.subject == "uid-1"
    assert access.scopes == ["mcp:read"]
    assert access.claims == {"email": "person@example.com"}


async def test_inactive_token_is_rejected(verifier) -> None:
    verifier._http.post = _post(verifier, _Response(200, {"active": False}))

    assert await verifier.verify_token("token-1") is None


async def test_unreachable_authorization_server_fails_closed(verifier) -> None:
    import httpx

    verifier._http.post = AsyncMock(side_effect=httpx.ConnectError("boom"))

    assert await verifier.verify_token("token-1") is None


async def test_error_status_is_rejected(verifier) -> None:
    verifier._http.post = _post(verifier, _Response(500, {}))

    assert await verifier.verify_token("token-1") is None


async def test_result_is_cached_per_token(verifier) -> None:
    post = _post(
        verifier, _Response(200, {"active": True, "sub": "uid-1", "scope": "mcp:read"})
    )
    verifier._http.post = post

    first = await verifier.verify_token("token-1")
    second = await verifier.verify_token("token-1")
    await verifier.verify_token("token-2")

    assert first is second
    assert post.await_count == 2  # token-1 once, token-2 once


async def test_introspection_uses_form_encoding(verifier) -> None:
    post = _post(verifier, _Response(200, {"active": True, "sub": "uid-1"}))
    verifier._http.post = post

    await verifier.verify_token("token-1")

    args, kwargs = post.await_args
    assert args[0] == f"{AUTH_URL}/oauth/introspect"
    assert kwargs["data"] == {"token": "token-1"}
