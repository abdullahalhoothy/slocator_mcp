"""Configuration loading from config.json and secrets/."""

from __future__ import annotations

import json
from pathlib import Path

from slocator_mcp.config_factory import McpConfig


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_utf8_bom_in_secret_files_is_tolerated(tmp_path, monkeypatch) -> None:
    """Windows editors write a BOM; config loading must not fail on it."""
    _write(tmp_path / "config.json", {"public_base_url": "https://mcp.example.com"})
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "secrets_mcp.json").write_text(
        json.dumps({"signing_key": "signing"}), encoding="utf-8-sig"
    )
    monkeypatch.chdir(tmp_path)

    assert McpConfig.get_conf().signing_key == "signing"


def test_get_conf_reads_config_and_secrets(tmp_path, monkeypatch) -> None:
    _write(
        tmp_path / "config.json",
        {"public_base_url": "https://mcp.example.com", "scopes": "mcp:read,mcp:write"},
    )
    _write(
        tmp_path / "secrets" / "secrets_firebase.json",
        {
            "firebase_api_key": "web-key",
            "firebase_sp_path": "service_account.json",
            "google_client_id": "google-id",
        },
    )
    _write(tmp_path / "secrets" / "secrets_mcp.json", {"signing_key": "signing"})
    monkeypatch.chdir(tmp_path)

    conf = McpConfig.get_conf()

    assert conf.public_base_url == "https://mcp.example.com"
    assert conf.scope_list == ["mcp:read", "mcp:write"]
    assert conf.signing_key == "signing"
    assert conf.firebase_web_api_key == "web-key"
    assert conf.google_client_id == "google-id"
    assert conf.firebase_sp_path == str(tmp_path / "secrets" / "service_account.json")


def test_missing_secrets_leave_credentials_empty(tmp_path, monkeypatch) -> None:
    _write(tmp_path / "config.json", {"public_base_url": "https://mcp.example.com"})
    monkeypatch.chdir(tmp_path)

    conf = McpConfig.get_conf()

    assert conf.signing_key == ""
    assert conf.firebase_sp_path == ""


def test_unknown_keys_in_config_are_ignored(tmp_path, monkeypatch) -> None:
    _write(
        tmp_path / "config.json",
        {"public_base_url": "https://mcp.example.com", "not_a_field": "x"},
    )
    monkeypatch.chdir(tmp_path)

    conf = McpConfig.get_conf()

    assert not hasattr(conf, "not_a_field")


def test_resource_defaults_to_mcp_endpoint() -> None:
    assert (
        McpConfig(public_base_url="https://mcp.s-locator.com").resource
        == "https://mcp.s-locator.com/mcp"
    )


def test_explicit_resource_is_normalised() -> None:
    conf = McpConfig(
        public_base_url="https://mcp.s-locator.com",
        resource_url="https://mcp.s-locator.com/mcp/",
    )

    assert conf.resource == "https://mcp.s-locator.com/mcp"


def test_accepted_resources_cover_common_client_variants() -> None:
    accepted = McpConfig(
        public_base_url="https://mcp.s-locator.com"
    ).accepted_resources()

    assert "https://mcp.s-locator.com" in accepted
    assert "https://mcp.s-locator.com/mcp" in accepted


def test_production_flag() -> None:
    assert McpConfig(environment="production").is_production
    assert not McpConfig(environment="development").is_production
