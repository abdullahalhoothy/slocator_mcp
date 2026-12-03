"""Application assembly."""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager

from starlette.requests import Request
from starlette.responses import JSONResponse

from .auth import FirebaseIdentity, SlocatorOAuthProvider
from .auth.login import register_login_routes
from .backend import BackendClient
from .config_factory import CONF, McpConfig
from .log import configure as configure_logging
from .log import get_logger
from .server import build_server
from .store import build_store
from .tools import register_lookup_tools

logger = get_logger(__name__)


def build_app(settings: McpConfig | None = None):
    settings = settings or CONF
    configure_logging(settings.log_level)
    _ensure_signing_key(settings)

    store = build_store(settings.state_store_url)
    identity = FirebaseIdentity(
        settings.firebase_sp_path,
        settings.firebase_web_api_key,
        settings.firebase_sign_in_url,
    )
    backend = BackendClient(
        settings.backend_url,
        identity,
        timeout=settings.backend_timeout_seconds,
        max_result_chars=settings.max_result_chars,
    )
    provider = SlocatorOAuthProvider(settings, store)

    @asynccontextmanager
    async def lifespan(_app):
        logger.info(
            "S Locator MCP starting: issuer=%s resource=%s",
            settings.issuer,
            settings.resource,
        )
        try:
            yield
        finally:
            await backend.aclose()
            await identity.aclose()

    mcp = build_server(settings=settings, provider=provider, lifespan=lifespan)
    register_lookup_tools(mcp, backend)
    register_login_routes(mcp, settings, provider, identity, backend)

    @mcp.custom_route("/healthz", methods=["GET"])
    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    app = mcp.http_app(path="/mcp", stateless_http=True)
    # Exposed for integration tests and operational introspection.
    app.state.settings = settings
    app.state.oauth_provider = provider
    return app


def _ensure_signing_key(settings: McpConfig) -> None:
    if settings.signing_key:
        return
    if settings.is_production:
        raise RuntimeError(
            "secrets/secrets_mcp.json must define signing_key in production. "
            'Generate one with `python -c "import secrets; '
            'print(secrets.token_urlsafe(48))"`.'
        )
    settings.signing_key = secrets.token_urlsafe(48)
    logger.warning(
        "secrets/secrets_mcp.json has no signing_key; generated an ephemeral one. "
        "Issued tokens will not survive a restart and will not work across replicas."
    )
