"""OAuth flow tests covering the full authorize -> token -> refresh -> revoke path."""

from __future__ import annotations

import pytest
from mcp.server.auth.provider import AuthorizationParams
from mcp.shared.auth import OAuthClientInformationFull

from slocator_mcp.auth.provider import SlocatorOAuthProvider
from slocator_mcp.config_factory import McpConfig
from slocator_mcp.store import MemoryStateStore

REDIRECT = "https://claude.ai/api/mcp/auth_callback"
CODE_CHALLENGE = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.fixture
def provider() -> SlocatorOAuthProvider:
    settings = McpConfig(
        public_base_url="http://localhost:8000",
        signing_key="test-signing-key-that-is-long-enough",
        scopes="mcp:read",
    )
    return SlocatorOAuthProvider(settings, MemoryStateStore())


async def _client(provider: SlocatorOAuthProvider) -> OAuthClientInformationFull:
    client = OAuthClientInformationFull(
        client_id="test-client",
        client_name="Test client",
        redirect_uris=[REDIRECT],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
        scope="mcp:read",
    )
    await provider.register_client(client)
    return client


def _params(provider: SlocatorOAuthProvider) -> AuthorizationParams:
    return AuthorizationParams(
        state="state-123",
        scopes=["mcp:read"],
        code_challenge=CODE_CHALLENGE,
        redirect_uri=REDIRECT,
        redirect_uri_provided_explicitly=True,
        resource=provider._settings.resource,
    )


async def test_registration_round_trip(provider: SlocatorOAuthProvider) -> None:
    await _client(provider)

    stored = await provider.get_client("test-client")

    assert stored is not None
    assert str(stored.redirect_uris[0]) == REDIRECT


async def test_authorize_redirects_to_login_and_stores_request(
    provider: SlocatorOAuthProvider,
) -> None:
    client = await _client(provider)

    url = await provider.authorize(client, _params(provider))

    assert url.startswith("http://localhost:8000/login?request=")
    request_id = url.split("request=", 1)[1]
    pending = await provider.peek_login_request(request_id)
    assert pending is not None
    assert pending["client_id"] == "test-client"
    assert pending["state"] == "state-123"


async def test_authorize_rejects_unregistered_redirect(
    provider: SlocatorOAuthProvider,
) -> None:
    client = await _client(provider)
    params = _params(provider)
    params.redirect_uri = "https://evil.example/callback"

    with pytest.raises(ValueError):
        await provider.authorize(client, params)


async def test_authorize_rejects_foreign_resource(
    provider: SlocatorOAuthProvider,
) -> None:
    client = await _client(provider)
    params = _params(provider)
    params.resource = "https://other.example/mcp"

    with pytest.raises(ValueError):
        await provider.authorize(client, params)


async def test_authorization_code_exchange_issues_usable_tokens(
    provider: SlocatorOAuthProvider,
) -> None:
    client = await _client(provider)
    url = await provider.authorize(client, _params(provider))
    request = await provider.take_login_request(url.split("request=", 1)[1])
    assert request is not None

    code = await provider.issue_authorization_code(
        request, subject="uid-1", email="a@b.c"
    )
    authorization_code = await provider.load_authorization_code(client, code)
    assert authorization_code is not None

    token = await provider.exchange_authorization_code(client, authorization_code)

    assert token.token_type == "Bearer"
    assert token.refresh_token
    access = await provider.load_access_token(token.access_token)
    assert access is not None
    assert access.subject == "uid-1"
    assert access.scopes == ["mcp:read"]
    assert access.claims == {"email": "a@b.c"}


async def test_authorization_code_is_single_use(
    provider: SlocatorOAuthProvider,
) -> None:
    client = await _client(provider)
    url = await provider.authorize(client, _params(provider))
    request = await provider.take_login_request(url.split("request=", 1)[1])
    assert request is not None
    code = await provider.issue_authorization_code(request, subject="uid-1", email=None)
    authorization_code = await provider.load_authorization_code(client, code)
    assert authorization_code is not None

    await provider.exchange_authorization_code(client, authorization_code)

    assert await provider.load_authorization_code(client, code) is None


async def test_refresh_token_rotates_access_token(
    provider: SlocatorOAuthProvider,
) -> None:
    client = await _client(provider)
    url = await provider.authorize(client, _params(provider))
    request = await provider.take_login_request(url.split("request=", 1)[1])
    assert request is not None
    code = await provider.issue_authorization_code(
        request, subject="uid-1", email="a@b.c"
    )
    authorization_code = await provider.load_authorization_code(client, code)
    assert authorization_code is not None
    token = await provider.exchange_authorization_code(client, authorization_code)

    refresh = await provider.load_refresh_token(client, token.refresh_token)
    assert refresh is not None
    refreshed = await provider.exchange_refresh_token(client, refresh, ["mcp:read"])

    access = await provider.load_access_token(refreshed.access_token)
    assert access is not None
    assert access.subject == "uid-1"


async def test_revoked_token_stops_resolving(provider: SlocatorOAuthProvider) -> None:
    client = await _client(provider)
    url = await provider.authorize(client, _params(provider))
    request = await provider.take_login_request(url.split("request=", 1)[1])
    assert request is not None
    code = await provider.issue_authorization_code(request, subject="uid-1", email=None)
    authorization_code = await provider.load_authorization_code(client, code)
    assert authorization_code is not None
    token = await provider.exchange_authorization_code(client, authorization_code)
    access = await provider.load_access_token(token.access_token)
    assert access is not None

    await provider.revoke_token(access)

    assert await provider.load_access_token(token.access_token) is None


async def test_tokens_signed_for_another_audience_are_rejected(
    provider: SlocatorOAuthProvider,
) -> None:
    import jwt

    foreign = jwt.encode(
        {
            "iss": provider.canonical_issuer,
            "aud": "https://other.example/mcp",
            "sub": "uid-1",
            "iat": 0,
            "exp": 4_102_444_800,
            "jti": "x",
            "typ": "access",
        },
        provider._settings.signing_key,
        algorithm="HS256",
    )

    assert await provider.load_access_token(foreign) is None
