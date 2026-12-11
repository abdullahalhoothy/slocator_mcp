"""HTTP client for backend2.

Calls carry the caller's own access token, which is a Firebase ID token issued by
auth-service. backend2 validates it exactly as it validates a web session, so
credits, permissions and response encryption behave identically. Nothing here
mints or stores credentials.
"""

from __future__ import annotations

import asyncio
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


# What the model should be told when backend2 fails. The raw body is often a
# relayed HTTP-client error carrying our internal hostname, so those are
# replaced with the status meaning instead.
_STATUS_HINTS = {
    400: "S Locator rejected that request.",
    401: "Your S Locator session is no longer valid. Sign in again.",
    403: "That account is not allowed to do this.",
    404: "S Locator has no data for that request.",
    413: "That request was too large. Narrow it and try again.",
    429: "S Locator is rate limiting this account. Wait a moment and retry.",
    500: "S Locator hit an internal error. Try again shortly.",
}


def _fallback_message(status_code: int) -> str:
    return _STATUS_HINTS.get(
        status_code, f"S Locator returned HTTP {status_code}."
    )


def _error_message(response: httpx.Response) -> str:
    status = response.status_code
    try:
        body = response.json()
    except ValueError:
        return _fallback_message(status)
    detail = body.get("detail", body)
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("error") or detail
    text = str(detail).strip()
    if not text or "for url" in text or "Client error" in text:
        # A relayed client error names our internal endpoint; say what it means.
        return _fallback_message(status)
    return text


def _safe_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return {"raw": response.text}


class BackendClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 30.0,
        max_result_chars: int = 30_000,
    ) -> None:
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout)
        self.max_result_chars = max_result_chars

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _send(
        self,
        token: str,
        path: str,
        body: dict[str, Any] | None,
        message: str,
        method: str,
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}"}
        if method.upper() == "GET":
            # A few backend2 routes are GET with query params (wallet,
            # payment methods, categories) rather than POST envelopes.
            return await self._http.get(path, params=body or {}, headers=headers)
        return await self._http.post(
            path,
            json=_envelope(body, message),
            headers=headers,
        )

    async def call(
        self,
        token: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        message: str = "",
        method: str = "POST",
    ) -> Any:
        response = await self._send(token, path, body, message, method)
        # Multi-step tools can burst past the backend's rate limiter; a
        # rejected request was not processed, so one short retry is safe.
        if response.status_code == 429:
            await asyncio.sleep(2.0)
            response = await self._send(token, path, body, message, method)
        if response.status_code >= 400:
            raise BackendError(
                response.status_code, _error_message(response), _safe_json(response)
            )
        return decrypt_payload(token, _safe_json(response))


__all__ = ["BackendClient", "BackendError", "decrypt_payload"]
