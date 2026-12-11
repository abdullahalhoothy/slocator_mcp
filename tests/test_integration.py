"""End-to-end wiring: an authorized request reaches the tool registry.

The token verifier is injected so the test does not depend on Google's
certificate endpoint; everything above it — provider construction, protected
resource metadata, the MCP mount and the tool schemas — is the real thing.
"""

from __future__ import annotations

import json
from importlib.metadata import version

from fastmcp.server.auth import AccessToken, TokenVerifier
from starlette.testclient import TestClient

from slocator_mcp.app import build_app
from slocator_mcp.config_factory import McpConfig

BASE_URL = "https://mcp.s-locator.com"
AUTH_URL = "https://auth.s-locator.com"


class StubVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        if token != "stub-token":
            return None
        return AccessToken(
            token=token,
            client_id="stub",
            scopes=["mcp:read"],
            expires_at=None,
            resource=None,
            subject="uid-1",
            claims={"email": "person@example.com"},
        )


def _app():
    return build_app(
        McpConfig(
            public_base_url=BASE_URL,
            authorization_server_url=AUTH_URL,
        ),
        verifier=StubVerifier(base_url=BASE_URL),
    )


def _rpc_payload(response) -> dict:
    if response.headers["content-type"].startswith("text/event-stream"):
        for line in response.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        raise AssertionError("no SSE data frame in response")
    return response.json()


def _list_tools() -> dict[str, dict]:
    headers = {
        "Authorization": "Bearer stub-token",
        "Accept": "application/json, text/event-stream",
    }
    with TestClient(_app()) as client:
        response = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            headers=headers,
        )
    assert response.status_code == 200, response.text
    return {tool["name"]: tool for tool in _rpc_payload(response)["result"]["tools"]}


def test_authorized_request_lists_the_v1_tools() -> None:
    assert set(_list_tools()) == {
        "resolve_place",
        "list_areas",
        "list_categories",
        "list_cities",
        "get_area_details",
        "get_area_boundaries",
        "find_places_in_districts",
        "find_places_nearby",
        "competitor_summary",
        "analyze_demographics",
        "analyze_real_estate",
        "compare_areas",
        "check_account",
    }


def test_server_identity_is_ours_not_the_framework_s() -> None:
    headers = {
        "Authorization": "Bearer stub-token",
        "Accept": "application/json, text/event-stream",
    }
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "0"},
        },
    }
    with TestClient(_app()) as client:
        response = client.post("/mcp", json=payload, headers=headers)

    assert response.status_code == 200, response.text
    server_info = _rpc_payload(response)["result"]["serverInfo"]
    assert server_info["name"] == "slocator"
    assert server_info["version"] == version("slocator-mcp")
    assert server_info["websiteUrl"] == "https://s-locator.com"


def test_tool_schemas_are_usable_by_a_model() -> None:
    analyze = _list_tools()["analyze_demographics"]

    assert analyze["description"].strip()
    assert analyze["inputSchema"]["type"] == "object"
    properties = analyze["inputSchema"]["properties"]
    assert "polygons" in properties
    assert "sample" in properties
    assert "polygons" in analyze["inputSchema"]["required"]


def test_every_tool_declares_a_title_and_risk_annotations() -> None:
    """Directory review reads titles and hints, not prose descriptions."""
    for name, tool in _list_tools().items():
        annotations = tool.get("annotations") or {}
        assert tool.get("title"), f"{name}: no title"
        assert annotations.get("title") == tool["title"], f"{name}: title mismatch"
        assert annotations.get("readOnlyHint") is not None, f"{name}: readOnlyHint"
        assert annotations.get("destructiveHint") is not None, f"{name}: destructiveHint"
        assert annotations.get("openWorldHint") is not None, f"{name}: openWorldHint"


def test_paid_analysis_is_not_advertised_as_read_only() -> None:
    """A full analysis consumes credits, so clients must not treat it as a safe read."""
    tools = _list_tools()

    for name in ("analyze_demographics", "analyze_real_estate"):
        annotations = tools[name]["annotations"]
        assert annotations["readOnlyHint"] is False
        assert annotations["destructiveHint"] is False
        assert annotations["openWorldHint"] is False

    for name in (
        "resolve_place",
        "list_areas",
        "list_categories",
        "list_cities",
        "get_area_details",
        "get_area_boundaries",
        "find_places_in_districts",
        "find_places_nearby",
        "competitor_summary",
        "compare_areas",
        "check_account",
    ):
        assert tools[name]["annotations"]["readOnlyHint"] is True
