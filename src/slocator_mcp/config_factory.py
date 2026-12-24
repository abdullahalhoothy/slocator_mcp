"""Configuration loader, mirroring backend2's ``config_factory``.

Non-secret settings live in ``config.json`` at the project root. This service
holds no credentials: access tokens are Firebase ID tokens issued by
auth-service, and verification uses Google's published signing certificates.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

CONFIG_FILENAME = "config.json"


def project_root() -> Path:
    """Locate the directory holding ``config.json``.

    Checked in order because the service runs from a checkout during development
    and from the container's working directory in production.
    """
    candidates = [Path.cwd(), Path(__file__).resolve().parents[2]]
    for candidate in candidates:
        if (candidate / CONFIG_FILENAME).is_file():
            return candidate
    return candidates[0]


@dataclass
class McpConfig:
    environment: str = "development"

    # Public identity of this resource server. The OAuth flow itself is served
    # by auth-service, which may share this origin or live elsewhere.
    public_base_url: str = "http://localhost:8001"
    authorization_server_url: str = "http://localhost:8001"
    resource_name: str = "S Locator"
    service_documentation_url: str = ""
    website_url: str = "https://s-locator.com"
    app_base_url: str = "https://app.s-locator.com"

    backend_url: str = "http://localhost:8000"
    backend_timeout_seconds: float = 30.0
    max_result_chars: int = 30_000

    scopes: str = "mcp:read"
    port: int = 8001
    log_level: str = "INFO"

    @classmethod
    def get_conf(cls) -> McpConfig:
        conf = cls()
        config_path = project_root() / CONFIG_FILENAME
        if not config_path.is_file():
            return conf
        # utf-8-sig tolerates a BOM, which Windows editors add by default.
        data = json.loads(config_path.read_text(encoding="utf-8-sig"))
        for key, value in data.items():
            if hasattr(conf, key):
                setattr(conf, key, value)
        return conf

    # --- derived ----------------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def resource(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/mcp"

    @property
    def docs_url(self) -> str:
        """Where the connector guide is published, served by this service."""
        return self.service_documentation_url or f"{self.public_base_url.rstrip('/')}/docs"

    @property
    def scope_list(self) -> list[str]:
        return [scope for scope in self.scopes.replace(",", " ").split() if scope]


CONF = McpConfig.get_conf()
