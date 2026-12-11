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
