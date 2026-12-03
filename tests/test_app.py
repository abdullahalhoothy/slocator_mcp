"""Wiring tests: the discovery documents clients actually read.

These are the checks that catch a broken connector before a client ever tries:
wrong resource identifier, missing PKCE support, or a 401 without the
``resource_metadata`` hint that starts OAuth discovery.
"""

from __future__ import annotations

from starlette.testclient import TestClient

from slocator_mcp.app import build_app
from slocator_mcp.config_factory import McpConfig

BASE_URL = "https://mcp.s-locator.com"


def _client() -> TestClient:
    settings = McpConfig(public_base_url=BASE_URL, signing_key="x" * 40)
    return TestClient(build_app(settings))


def test_protected_resource_metadata_points_at_the_mcp_endpoint() -> None:
    with _client() as client:
        response = client.get("/.well-known/oauth-protected-resource/mcp")

    assert response.status_code == 200
    assert response.json()["resource"] == f"{BASE_URL}/mcp"


def test_authorization_server_metadata_advertises_pkce_and_registration() -> None:
    with _client() as client:
        body = client.get("/.well-known/oauth-authorization-server").json()

    assert "S256" in body["code_challenge_methods_supported"]
    assert body["authorization_endpoint"].endswith("/authorize")
    assert body["token_endpoint"].endswith("/token")
    assert body["registration_endpoint"].endswith("/register")


def test_unauthenticated_request_challenges_with_resource_metadata() -> None:
    with _client() as client:
        response = client.post(
            "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        )

    assert response.status_code == 401
    assert "resource_metadata=" in response.headers["www-authenticate"]


def test_login_rejects_unknown_request_id() -> None:
    with _client() as client:
        response = client.get("/login", params={"request": "not-a-real-request"})

    assert response.status_code == 400


def test_healthcheck() -> None:
    with _client() as client:
        assert client.get("/healthz").json() == {"status": "ok"}
