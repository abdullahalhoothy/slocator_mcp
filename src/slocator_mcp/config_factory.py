"""Configuration loader, mirroring backend2's ``config_factory``.

Non-secret settings live in ``config.json`` at the project root. Credentials live
in ``secrets/`` as JSON files with the same names and shapes backend2 uses, so an
operator can copy them across without translation:

- ``secrets/secrets_firebase.json`` — ``firebase_api_key``, ``firebase_sp_path``,
  ``google_client_id``
- ``secrets/secrets_mcp.json`` — ``signing_key``
- the service account JSON named by ``firebase_sp_path``

Nothing is read from the environment.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

CONFIG_FILENAME = "config.json"
DEFAULT_SECRETS_DIR = "secrets"


def _project_root() -> Path:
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
    # --- from config.json -------------------------------------------------
    environment: str = "development"
    public_base_url: str = "http://localhost:8100"
    issuer_url: str | None = None
    resource_url: str | None = None
    service_documentation_url: str = "https://app.s-locator.com"

    backend_url: str = "http://localhost:8000"
    backend_timeout_seconds: float = 30.0
    max_result_chars: int = 30_000

    scopes: str = "mcp:read"
    allow_dynamic_registration: bool = True
    access_token_ttl_seconds: int = 3600
    refresh_token_ttl_seconds: int = 2_592_000
    auth_code_ttl_seconds: int = 300
    login_request_ttl_seconds: int = 600

    state_store_url: str = ""
    log_level: str = "INFO"

    login_page_title: str = "Connect S Locator"
    login_device_name: str = "Slocator MCP"
    port: int = 8100
    secrets_dir: str = DEFAULT_SECRETS_DIR

    # --- from secrets/ ----------------------------------------------------
    signing_key: str = ""
    firebase_web_api_key: str = ""
    firebase_sp_path: str = ""
    google_client_id: str = ""
    firebase_sign_in_url: str = (
        "https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken"
    )

    @classmethod
    def get_conf(cls) -> McpConfig:
        conf = cls()
        root = _project_root()

        config_path = root / CONFIG_FILENAME
        data: dict = {}
        if config_path.is_file():
            # utf-8-sig tolerates a BOM, which Windows editors add by default.
            data = json.loads(config_path.read_text(encoding="utf-8-sig"))
            for key, value in data.items():
                if hasattr(conf, key):
                    setattr(conf, key, value)

        conf.secrets_dir = str(root / data.get("secrets_dir", DEFAULT_SECRETS_DIR))
        conf._load_firebase_secrets()
        conf._load_mcp_secrets()
        return conf

    def _load_firebase_secrets(self) -> None:
        path = Path(self.secrets_dir) / "secrets_firebase.json"
        if not path.is_file():
            return
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        self.firebase_web_api_key = data.get("firebase_api_key", "")
        self.google_client_id = data.get("google_client_id", "")
        service_account = data.get("firebase_sp_path", "")
        if service_account:
            self.firebase_sp_path = str(Path(self.secrets_dir) / service_account)

    def _load_mcp_secrets(self) -> None:
        path = Path(self.secrets_dir) / "secrets_mcp.json"
        if not path.is_file():
            return
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        self.signing_key = data.get("signing_key", "")

    # --- derived ----------------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def issuer(self) -> str:
        return (self.issuer_url or self.public_base_url).rstrip("/")

    @property
    def resource(self) -> str:
        return (self.resource_url or f"{self.public_base_url.rstrip('/')}/mcp").rstrip(
            "/"
        )

    @property
    def scope_list(self) -> list[str]:
        return [scope for scope in self.scopes.replace(",", " ").split() if scope]

    def accepted_resources(self) -> set[str]:
        """Resource identifiers this server will mint tokens for.

        Clients may send the MCP endpoint with or without a trailing slash, or
        the bare origin, so every variant is normalised and compared.
        """
        base = self.public_base_url.rstrip("/")
        return {self.resource, base, f"{base}/mcp"}


CONF = McpConfig.get_conf()
