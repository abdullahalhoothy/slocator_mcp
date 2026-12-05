"""Configuration loading from config.json."""

from __future__ import annotations

import json
from pathlib import Path

from slocator_mcp.config_factory import McpConfig


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_get_conf_reads_config_json(tmp_path, monkeypatch) -> None:
    _write(
        tmp_path / "config.json",
        {
            "public_base_url": "https://mcp.example.com",
            "authorization_server_url": "https://auth.example.com",
            "scopes": "mcp:read,mcp:write",
        },
    )
    monkeypatch.chdir(tmp_path)

    conf = McpConfig.get_conf()

    assert conf.public_base_url == "https://mcp.example.com"
    assert conf.authorization_server_url == "https://auth.example.com"
    assert conf.scope_list == ["mcp:read", "mcp:write"]


def test_missing_config_falls_back_to_defaults(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    conf = McpConfig.get_conf()

    assert conf.port == 8001


def test_utf8_bom_in_config_is_tolerated(tmp_path, monkeypatch) -> None:
    """Windows editors write a BOM; config loading must not fail on it."""
    (tmp_path / "config.json").write_text(
        json.dumps({"port": 9000}), encoding="utf-8-sig"
    )
    monkeypatch.chdir(tmp_path)

    assert McpConfig.get_conf().port == 9000


def test_unknown_keys_are_ignored(tmp_path, monkeypatch) -> None:
    _write(tmp_path / "config.json", {"not_a_field": "x"})
    monkeypatch.chdir(tmp_path)

    assert not hasattr(McpConfig.get_conf(), "not_a_field")


def test_resource_is_the_mcp_endpoint() -> None:
    conf = McpConfig(public_base_url="https://mcp.s-locator.com")

    assert conf.resource == "https://mcp.s-locator.com/mcp"


def test_resource_tolerates_trailing_slash() -> None:
    conf = McpConfig(public_base_url="https://mcp.s-locator.com/")

    assert conf.resource == "https://mcp.s-locator.com/mcp"


def test_production_flag() -> None:
    assert McpConfig(environment="production").is_production
    assert not McpConfig(environment="development").is_production
