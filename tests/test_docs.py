"""The connector guide is served by this service, not by another repository.

The markdown source lives in ``docs/`` next to the code it describes, so these
tests also protect the two things that would silently break publishing: the file
not shipping in the image, and its YAML header leaking onto the page.
"""

from __future__ import annotations

from starlette.testclient import TestClient

from slocator_mcp.app import build_app
from slocator_mcp.config_factory import McpConfig

BASE_URL = "https://mcp.s-locator.com"
AUTH_URL = "https://auth.s-locator.com"


def _client() -> TestClient:
    return TestClient(
        build_app(
            McpConfig(public_base_url=BASE_URL, authorization_server_url=AUTH_URL)
        )
    )


def test_docs_page_is_public() -> None:
    with _client() as client:
        response = client.get("/docs")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Using S Locator in Claude" in response.text


def test_docs_page_renders_markdown_and_drops_the_frontmatter() -> None:
    with _client() as client:
        text = client.get("/docs").text

    assert "<h1" in text
    assert "<table" in text
    assert "title: Using S Locator in Claude" not in text
    assert "<script" not in text


def test_docs_page_resolves_with_a_trailing_slash() -> None:
    with _client() as client:
        assert client.get("/docs/").status_code == 200


def test_protected_resource_metadata_advertises_the_docs_page() -> None:
    with _client() as client:
        body = client.get("/.well-known/oauth-protected-resource/mcp").json()

    assert body["resource_documentation"] == f"{BASE_URL}/docs"
