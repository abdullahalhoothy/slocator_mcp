"""End-to-end wiring: an authorized request reaches the tool registry.

This is the check that catches a broken auth integration before a real client
tries it — discovery documents can be perfect while the MCP endpoint still
rejects a token it issued itself.
"""

from __future__ import annotations

import asyncio
import json

from mcp.server.auth.provider import AuthorizationParams
from mcp.shared.auth import OAuthClientInformationFull
from starlette.testclient import TestClient

from slocator_mcp.app import build_app
from slocator_mcp.config_factory import McpConfig

BASE_URL = "https://mcp.s-locator.com"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"


def _app():
    return build_app(McpConfig(public_base_url=BASE_URL, signing_key="x" * 40))


async def _access_token(app) -> str:
    provider = app.state.oauth_provider
    client = OAuthClientInformationFull(
        client_id="integration-client",
        redirect_uris=[REDIRECT],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
        scope="mcp:read",
    )
    await provider.register_client(client)
    params = AuthorizationParams(
        state=None,
        scopes=["mcp:read"],
        code_challenge="E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
        redirect_uri=REDIRECT,
        redirect_uri_provided_explicitly=True,
        resource=None,
    )
    url = await provider.authorize(client, params)
    request = await provider.take_login_request(url.split("request=", 1)[1])
    code = await provider.issue_authorization_code(request, subject="uid-1", email=None)
    authorization_code = await provider.load_authorization_code(client, code)
    token = await provider.exchange_authorization_code(client, authorization_code)
    return token.access_token


def _rpc_payload(response) -> dict:
    if response.headers["content-type"].startswith("text/event-stream"):
        for line in response.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise AssertionError("no SSE data frame in response")
    return response.json()


def _list_tools(app) -> dict[str, dict]:
    token = asyncio.run(_access_token(app))
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
    }
    with TestClient(app) as client:
        response = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            headers=headers,
        )
    assert response.status_code == 200, response.text
    return {tool["name"]: tool for tool in _rpc_payload(response)["result"]["tools"]}


def test_authorized_request_lists_the_v1_tools() -> None:
    tools = _list_tools(_app())

    assert set(tools) == {
        "list_areas",
        "get_area_details",
        "get_area_boundaries",
        "analyze_area",
        "find_places",
    }


def test_tool_schemas_are_usable_by_a_model() -> None:
    analyze = _list_tools(_app())["analyze_area"]

    assert analyze["description"].strip()
    assert analyze["inputSchema"]["type"] == "object"
    properties = analyze["inputSchema"]["properties"]
    assert "polygons" in properties
    assert "sample" in properties
    assert "polygons" in analyze["inputSchema"]["required"]
