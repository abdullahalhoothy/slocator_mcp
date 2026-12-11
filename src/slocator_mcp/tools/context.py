"""Shared plumbing every tool module builds on.

A tool module is a single file exposing ``register(mcp, ctx)``. It receives a
:class:`ToolContext` — the caller's access token, the backend client and the
server settings — and registers its tools on the FastMCP instance. Tools never
touch each other; shared behaviour (auth, backend calls, error mapping, result
shaping) lives here so adding or deleting a tool file cannot break the rest.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import httpx
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_access_token

from ..backend import BackendClient, BackendError
from ..config_factory import McpConfig
from ..log import get_logger
from ..shape import limit_payload, reconcile_completeness

logger = get_logger(__name__)

DEFAULT_COUNTRY = "Saudi Arabia"

# Backend error details sometimes embed internal hostnames or file paths
# (e.g. a 404 for an unsupported city). Never forward those to the model.
_INTERNAL_DETAIL = re.compile(
    r"(https?://[^\s'\"]+|/[A-Za-z0-9_.\-/]+|[\w.\-]+\.(?:local|internal|svc|cluster\.local)\b)",
    re.IGNORECASE,
)


def sanitize_message(message: str) -> str:
    """Strip internal-looking fragments from a backend error message."""
    cleaned = _INTERNAL_DETAIL.sub("[internal]", message)
    return re.sub(r"\s+", " ", cleaned).strip()


@dataclass
class ToolContext:
    backend: BackendClient
    settings: McpConfig

    # --- identity ---------------------------------------------------------
    def access(self):
        token = get_access_token()
        if token is None or not token.subject:
            raise ToolError("This tool needs a signed-in S Locator account.")
        return token

    @property
    def token(self) -> str:
        return self.access().token

    @property
    def user_id(self) -> str:
        return self.access().subject

    # --- backend calls ----------------------------------------------------
    async def call(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        message: str = "",
        shape: bool = True,
        method: str = "POST",
    ) -> Any:
        """Call backend2 with the caller's token; map errors to ToolError.

        ``shape=False`` returns the raw (decrypted) payload for tools that
        need to post-process it before the size limiter runs.
        """
        try:
            payload = await self.backend.call(
                self.token, path, body, message=message, method=method
            )
        except BackendError as error:
            raise ToolError(sanitize_message(str(error))) from error
        except httpx.TimeoutException as error:
            raise ToolError(
                "S Locator did not answer in time. Try a smaller area or retry."
            ) from error
        except httpx.HTTPError as error:
            raise ToolError("Could not reach S Locator right now.") from error
        except Exception as error:
            # Anything else is a bug or an unexpected upstream shape; log it
            # and keep the raw detail out of the model's context.
            logger.exception("Unexpected failure calling %s", path)
            raise ToolError(
                "S Locator could not complete that request. Try again shortly."
            ) from error
        if shape:
            return limit_payload(payload, self.backend.max_result_chars)
        return payload

    async def call_raw(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        message: str = "",
        method: str = "POST",
    ) -> Any:
        return await self.call(
            path, body, message=message, shape=False, method=method
        )

    def finish(self, payload: Any) -> Any:
        """The single exit for tool results.

        Applies the size limiter, then settles completeness so the two can
        never disagree — whichever tool built the payload.
        """
        return reconcile_completeness(
            limit_payload(payload, self.backend.max_result_chars)
        )


def require_city(city_name: str | None) -> str:
    """Cities are never defaulted: a silent Riyadh fallback misleads users."""
    if not city_name or not city_name.strip():
        raise ToolError(
            "city_name is required. Ask the user which city they mean, or "
            "call list_cities to see the cities this platform covers."
        )
    return city_name.strip()


def unwrap(payload: Any) -> Any:
    """Return the ``data`` envelope's payload when present."""
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload
