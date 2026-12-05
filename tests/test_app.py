"""Wiring tests for the resource-server half of the OAuth contract.

This service no longer serves the authorization flow, so what matters here is
that it advertises the right authorization server and demands a token.
"""

from __future__ import annotations

from starlette.testclient import TestClient

from slocator_mcp.app import build_app
from slocator_mcp.config_factory import McpConfig

BASE_URL = "https://mcp.s-locator.com"
AUTH_URL = "https://auth.s-locator.com"


def _client() -> TestClient:
    settings = McpConfig(
        public_base_url=BASE_URL,
        authorization_server_url=AUTH_URL,
    )
    return TestClient(build_app(settings))


def test_protected_resource_metadata_points_at_this_endpoint() -> None:
    with _client() as client:
        body = client.get("/.well-known/oauth-protected-resource/mcp").json()

    assert body["resource"] == f"{BASE_URL}/mcp"
    assert body["authorization_servers"] == [AUTH_URL]


def test_authorization_server_metadata_is_not_served_here() -> None:
    """Discovery belongs to auth-service; serving it from two places invites drift."""
    with _client() as client:
        response = client.get("/.well-known/oauth-authorization-server")

    assert response.status_code == 404


def test_unauthenticated_request_challenges_with_resource_metadata() -> None:
    with _client() as client:
        response = client.post(
            "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        )

    assert response.status_code == 401
    assert "resource_metadata=" in response.headers["www-authenticate"]


def test_invalid_bearer_token_is_rejected() -> None:
    with _client() as client:
        response = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                "Authorization": "Bearer not-a-firebase-token",
                "Accept": "application/json, text/event-stream",
            },
        )

    assert response.status_code == 401


def test_healthcheck() -> None:
    with _client() as client:
        assert client.get("/healthz").json() == {"status": "ok"}
