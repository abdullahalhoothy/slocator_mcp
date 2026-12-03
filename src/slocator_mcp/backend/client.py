"""HTTP client for backend2.

Every user-scoped call carries a Firebase ID token minted for that user, so
backend2's JWT checks, credit enforcement and response encryption behave exactly
as they do for the web app. backend2 requires no changes.
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx

from ..log import get_logger
from .crypto import decrypt_payload

logger = get_logger(__name__)


class BackendError(RuntimeError):
    def __init__(self, status_code: int, message: str, payload: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


def _envelope(body: dict[str, Any] | None, message: str) -> dict[str, Any]:
    return {
        "message": message,
        "request_info": {"request_id": f"mcp-{uuid.uuid4()}"},
        "request_body": body or {},
    }


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return f"backend2 returned {response.status_code}"
    detail = body.get("detail", body)
    if isinstance(detail, dict):
        return str(detail.get("message") or detail.get("error") or detail)
    return str(detail)


def _safe_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return {"raw": response.text}


class BackendClient:
    def __init__(
        self,
        base_url: str,
        identity,
        *,
        timeout: float = 30.0,
        max_result_chars: int = 30_000,
    ) -> None:
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)
        self._identity = identity
        self.max_result_chars = max_result_chars

    async def aclose(self) -> None:
        await self._http.aclose()

    async def call(
        self,
        uid: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        message: str = "",
    ) -> Any:
        token = await self._identity.id_token_for(uid)
        payload = await self.call_with_token(token, path, body, message=message)
        return decrypt_payload(token, payload)

    async def call_with_token(
        self,
        token: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        message: str = "",
    ) -> Any:
        response = await self._http.post(
            path,
            json=_envelope(body, message),
            headers={"Authorization": f"Bearer {token}"},
        )
        if response.status_code >= 400:
            raise BackendError(
                response.status_code, _error_message(response), _safe_json(response)
            )
        return _safe_json(response)

    async def call_anonymous(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        message: str = "",
        headers: dict[str, str] | None = None,
    ) -> Any:
        """Call a backend2 endpoint that is itself the authentication step.

        Only used by the sign-in proxies; the caller's IP and user agent are
        forwarded so backend2's rate limiting still applies per person rather
        than to this service.
        """
        response = await self._http.post(
            path,
            json=_envelope(body, message),
            headers=headers or {},
        )
        if response.status_code >= 400:
            raise BackendError(
                response.status_code, _error_message(response), _safe_json(response)
            )
        return _safe_json(response)

    async def has_profile(self, uid: str, id_token: str) -> bool:
        """Confirm the account has an S Locator profile before issuing a token.

        Google sign-in provisions a profile on first use, exactly as the web app
        does, so a brand-new Google account is expected to pass. The check still
        rejects a Firebase identity that has no profile at all, which would
        otherwise fail every tool call later with a less useful error.
        """
        try:
            payload = await self.call_with_token(
                id_token, "/fastapi/user_profile", {"user_id": uid}, message="MCP link"
            )
        except BackendError as error:
            if error.status_code in (401, 403, 404):
                return False
            raise
        return bool(payload.get("data") if isinstance(payload, dict) else payload)


__all__ = ["BackendClient", "BackendError", "decrypt_payload"]
