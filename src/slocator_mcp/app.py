"""Application assembly."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastmcp.server.auth import RemoteAuthProvider
from starlette.requests import Request
from starlette.responses import JSONResponse

from .auth import IntrospectionTokenVerifier
from .backend import BackendClient
from .config_factory import CONF, McpConfig
from .docs import register_docs_routes
from .log import configure as configure_logging
from .log import get_logger
from .server import build_server
from .tools import ToolContext, register_all_tools

logger = get_logger(__name__)


def build_app(settings: McpConfig | None = None, verifier=None):
    """Build the ASGI app.

    ``verifier`` is injectable so tests can skip the network; in production it
    introspects tokens against auth-service.
    """
    settings = settings or CONF
    configure_logging(settings.log_level)

    verifier = verifier or IntrospectionTokenVerifier(
        settings.authorization_server_url, base_url=settings.public_base_url
    )
    provider = RemoteAuthProvider(
        token_verifier=verifier,
        authorization_servers=[settings.authorization_server_url],
        base_url=settings.public_base_url,
        scopes_supported=settings.scope_list,
        resource_name=settings.resource_name,
        resource_documentation=settings.docs_url,
    )
    backend = BackendClient(
        settings.backend_url,
        timeout=settings.backend_timeout_seconds,
        max_result_chars=settings.max_result_chars,
    )

    @asynccontextmanager
    async def lifespan(_app):
        logger.info(
            "S Locator MCP starting: resource=%s auth_server=%s",
            settings.resource,
            settings.authorization_server_url,
        )
        try:
            yield
        finally:
            await backend.aclose()
            close = getattr(verifier, "aclose", None)
            if close is not None:
                await close()

    mcp = build_server(settings=settings, provider=provider, lifespan=lifespan)
    register_all_tools(mcp, ToolContext(backend=backend, settings=settings))
    register_docs_routes(mcp, settings)

    @mcp.custom_route("/healthz", methods=["GET"])
    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    app = mcp.http_app(path="/mcp", stateless_http=True)
    # Exposed for integration tests and operational introspection.
    app.state.settings = settings
    return app
