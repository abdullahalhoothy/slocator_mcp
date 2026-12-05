"""Token verification by introspection.

The access token is a Firebase ID token, but this server does not verify it
itself: it asks auth-service, which owns identity. That keeps Firebase — its
project id, its service account and Google's signing certificates — entirely out
of this service.

Results are cached per token until shortly before its expiry, so a conversation
costs one introspection call rather than one per tool call.
"""

from __future__ import annotations

import hashlib
import time
from typing import Any

import httpx
from fastmcp.server.auth import AccessToken, TokenVerifier

from ..log import get_logger

logger = get_logger(__name__)

_MAX_CACHE_SECONDS = 60


class IntrospectionTokenVerifier(TokenVerifier):
    def __init__(
        self,
        authorization_server_url: str,
        *,
        base_url: str | None = None,
        required_scopes: list[str] | None = None,
        timeout: float = 10.0,
    ) -> None:
        super().__init__(base_url=base_url, required_scopes=required_scopes)
        self._endpoint = f"{authorization_server_url.rstrip('/')}/oauth/introspect"
        self._http = httpx.AsyncClient(timeout=timeout)
        self._cache: dict[str, tuple[AccessToken | None, float]] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    async def verify_token(self, token: str) -> AccessToken | None:
        key = hashlib.sha256(token.encode("utf-8")).hexdigest()
        cached = self._cache.get(key)
        if cached is not None and cached[1] > time.time():
            return cached[0]

        access = await self._introspect(token)
        ttl = _MAX_CACHE_SECONDS
        if access is not None and access.expires_at:
            ttl = max(0.0, min(_MAX_CACHE_SECONDS, access.expires_at - time.time()))
        self._cache[key] = (access, time.time() + ttl)
        return access

    async def _introspect(self, token: str) -> AccessToken | None:
        try:
            response = await self._http.post(self._endpoint, data={"token": token})
        except httpx.HTTPError as error:
            # Fail closed: an unverifiable token is not a valid token.
            logger.warning("Token introspection failed: %s", error)
            return None

        if response.status_code >= 400:
            logger.warning("Introspection returned %s", response.status_code)
            return None

        body: dict[str, Any] = response.json()
        if not body.get("active"):
            return None

        subject = body.get("sub")
        if not subject:
            return None

        return AccessToken(
            token=token,
            client_id=str(body.get("client_id", "")),
            scopes=str(body.get("scope", "")).split(),
            expires_at=body.get("exp"),
            resource=None,
            subject=subject,
            claims={"email": body.get("email")},
        )
