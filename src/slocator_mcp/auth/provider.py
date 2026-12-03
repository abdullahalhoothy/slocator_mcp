"""OAuth 2.1 authorization server for the MCP endpoint.

Claude and ChatGPT expect the same three things from an authorization server:
discovery metadata, a way to register a client, and an authorization-code flow
with PKCE. FastMCP's ``OAuthProvider`` supplies the HTTP surface and the PKCE
checks; this class supplies the decisions — who may register, where the user is
sent to sign in, and what identity ends up in the token.

Every provider method is a coroutine, as required by the MCP authorization
protocol.
"""

from __future__ import annotations

import secrets
import time
from typing import Any

import jwt
from fastmcp.server.auth import OAuthProvider
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    RefreshToken,
)
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from ..config_factory import McpConfig
from ..log import get_logger
from ..store import StateStore

logger = get_logger(__name__)

_ALGORITHM = "HS256"


def _normalise(value: str) -> str:
    return value.rstrip("/")


class SlocatorOAuthProvider(OAuthProvider):
    def __init__(self, settings: McpConfig, store: StateStore) -> None:
        super().__init__(
            base_url=settings.public_base_url,
            issuer_url=settings.issuer,
            service_documentation_url=settings.service_documentation_url,
            required_scopes=settings.scope_list,
            client_registration_options=ClientRegistrationOptions(
                enabled=settings.allow_dynamic_registration,
                valid_scopes=settings.scope_list,
                default_scopes=settings.scope_list,
            ),
            # FastMCP's revocation handler demands a client_secret even for
            # public DCR clients, so it cannot succeed for Claude or ChatGPT.
            # Leaving it disabled means the endpoint is not advertised, rather
            # than advertised and always failing. See README known gaps.
            revocation_options=RevocationOptions(enabled=False),
        )
        self._settings = settings
        self._store = store
        # The issuer clients compare against is the one FastMCP publishes, which
        # normalises a bare origin to a trailing slash. RFC 9207 requires exact
        # string comparison, so reuse it verbatim.
        self._issuer = str(self.issuer_url)

    @property
    def canonical_issuer(self) -> str:
        return self._issuer

    # ------------------------------------------------------------------
    # Client registration
    # ------------------------------------------------------------------
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        record = await self._store.get("client", client_id)
        if record is None:
            return None
        return OAuthClientInformationFull.model_validate(record)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        await self._store.set(
            "client", client_info.client_id, client_info.model_dump(mode="json")
        )
        logger.info("Registered OAuth client %s", client_info.client_id)

    # ------------------------------------------------------------------
    # Authorization request
    # ------------------------------------------------------------------
    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        redirect = str(params.redirect_uri)
        if params.redirect_uri_provided_explicitly:
            registered = [_normalise(str(uri)) for uri in (client.redirect_uris or [])]
            if _normalise(redirect) not in registered:
                raise ValueError("redirect_uri is not registered for this client")

        if not params.code_challenge:
            raise ValueError("PKCE code_challenge is required")

        if params.resource and not self.is_acceptable_resource(params.resource):
            raise ValueError("resource does not identify this MCP server")

        request_id = secrets.token_urlsafe(32)
        await self._store.set(
            "login_request",
            request_id,
            {
                "client_id": client.client_id,
                "redirect_uri": redirect,
                "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly,
                "code_challenge": params.code_challenge,
                "scopes": params.scopes or self._settings.scope_list,
                "state": params.state,
                "resource": params.resource or self._settings.resource,
            },
            ttl=self._settings.login_request_ttl_seconds,
        )
        return (
            f"{self._settings.public_base_url.rstrip('/')}/login?request={request_id}"
        )

    def is_acceptable_resource(self, value: str) -> bool:
        return _normalise(value) in {
            _normalise(resource) for resource in self._settings.accepted_resources()
        }

    # ------------------------------------------------------------------
    # Login handoff
    # ------------------------------------------------------------------
    async def peek_login_request(self, request_id: str) -> dict[str, Any] | None:
        """Read a pending login request without consuming it."""
        return await self._store.get("login_request", request_id)

    async def take_login_request(self, request_id: str) -> dict[str, Any] | None:
        """Consume a pending login request. Single use by design."""
        record = await self._store.get("login_request", request_id)
        if record is not None:
            await self._store.delete("login_request", request_id)
        return record

    async def issue_authorization_code(
        self, request: dict[str, Any], *, subject: str, email: str | None
    ) -> str:
        code = secrets.token_urlsafe(32)
        record = AuthorizationCode(
            code=code,
            scopes=list(request["scopes"]),
            expires_at=time.time() + self._settings.auth_code_ttl_seconds,
            client_id=request["client_id"],
            code_challenge=request["code_challenge"],
            redirect_uri=request["redirect_uri"],
            redirect_uri_provided_explicitly=request[
                "redirect_uri_provided_explicitly"
            ],
            resource=request["resource"],
            subject=subject,
        )
        ttl = self._settings.auth_code_ttl_seconds
        await self._store.set(
            "auth_code", code, record.model_dump(mode="json"), ttl=ttl
        )
        await self._store.set("auth_code_meta", code, {"email": email}, ttl=ttl)
        return code

    # ------------------------------------------------------------------
    # Authorization code exchange
    # ------------------------------------------------------------------
    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        record = await self._store.get("auth_code", authorization_code)
        if record is None:
            return None
        code = AuthorizationCode.model_validate(record)
        if code.client_id != client.client_id or code.expires_at <= time.time():
            return None
        return code

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        meta = await self._store.get("auth_code_meta", authorization_code.code) or {}
        await self._store.delete("auth_code", authorization_code.code)
        await self._store.delete("auth_code_meta", authorization_code.code)
        return self._issue_tokens(
            client_id=client.client_id,
            subject=authorization_code.subject or "",
            scopes=authorization_code.scopes,
            email=meta.get("email"),
        )

    # ------------------------------------------------------------------
    # Refresh
    # ------------------------------------------------------------------
    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        claims = await self._decode(refresh_token, expected_type="refresh")
        if claims is None or claims.get("client_id") != client.client_id:
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=claims["client_id"],
            scopes=str(claims.get("scope", "")).split(),
            expires_at=claims.get("exp"),
            resource=claims.get("aud"),
            subject=claims.get("sub"),
        )

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        requested = scopes or refresh_token.scopes
        if not set(requested).issubset(set(refresh_token.scopes)):
            raise ValueError("requested scopes exceed the original grant")
        claims = await self._decode(refresh_token.token, expected_type="refresh") or {}
        return self._issue_tokens(
            client_id=client.client_id,
            subject=refresh_token.subject or "",
            scopes=requested,
            email=claims.get("email"),
        )

    # ------------------------------------------------------------------
    # Access tokens
    # ------------------------------------------------------------------
    async def load_access_token(self, token: str) -> AccessToken | None:
        claims = await self._decode(token, expected_type="access")
        if claims is None:
            return None
        return AccessToken(
            token=token,
            client_id=claims.get("client_id", ""),
            scopes=str(claims.get("scope", "")).split(),
            expires_at=claims.get("exp"),
            resource=claims.get("aud"),
            subject=claims.get("sub"),
            claims={"email": claims.get("email")},
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        claims = await self._decode(
            token.token, expected_type=None, verify_expiry=False
        )
        if claims is None:
            return
        remaining = int(claims.get("exp", 0)) - int(time.time())
        if remaining > 0:
            await self._store.set(
                "revoked", claims["jti"], {"revoked": True}, ttl=remaining
            )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _issue_tokens(
        self,
        *,
        client_id: str,
        subject: str,
        scopes: list[str],
        email: str | None,
    ) -> OAuthToken:
        access_ttl = self._settings.access_token_ttl_seconds
        common = {
            "sub": subject,
            "client_id": client_id,
            "scope": " ".join(scopes),
            "email": email,
        }
        access_token = self._sign({**common, "typ": "access"}, ttl=access_ttl)
        refresh_token = self._sign(
            {**common, "typ": "refresh"}, ttl=self._settings.refresh_token_ttl_seconds
        )
        return OAuthToken(
            access_token=access_token,
            token_type="Bearer",
            expires_in=access_ttl,
            scope=" ".join(scopes),
            refresh_token=refresh_token,
        )

    def _sign(self, claims: dict[str, Any], *, ttl: int) -> str:
        now = int(time.time())
        payload = {
            "iss": self._issuer,
            "aud": self._settings.resource,
            "iat": now,
            "exp": now + ttl,
            "jti": secrets.token_urlsafe(16),
            **claims,
        }
        return jwt.encode(payload, self._settings.signing_key, algorithm=_ALGORITHM)

    async def _decode(
        self,
        token: str,
        *,
        expected_type: str | None,
        verify_expiry: bool = True,
    ) -> dict[str, Any] | None:
        options = {"require": ["exp", "iat", "iss", "aud"]}
        if not verify_expiry:
            options["verify_exp"] = False
        try:
            claims = jwt.decode(
                token,
                self._settings.signing_key,
                algorithms=[_ALGORITHM],
                audience=self._settings.resource,
                issuer=self._issuer,
                options=options,
            )
        except jwt.PyJWTError:
            return None
        if expected_type is not None and claims.get("typ") != expected_type:
            return None
        if await self._store.get("revoked", claims.get("jti", "")) is not None:
            return None
        return claims
