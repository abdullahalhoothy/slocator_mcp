"""Firebase identity bridge.

Two responsibilities:

1. Verify the Firebase ID token the login page obtained from backend2.
2. Mint a fresh ID token for a uid whenever backend2 is called.

Minting locally (custom token -> ``signInWithCustomToken``) means this service
never stores a user's browser session token, and the short-lived tokens are
cached only until shortly before expiry.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import firebase_admin
import httpx
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials

from ..log import get_logger

logger = get_logger(__name__)

_APP_NAME = "slocator-mcp"


@dataclass(frozen=True)
class FirebaseUser:
    uid: str
    email: str | None
    name: str | None


class FirebaseIdentity:
    def __init__(
        self, service_account_path: str, web_api_key: str, sign_in_url: str
    ) -> None:
        self._service_account_path = service_account_path
        self._web_api_key = web_api_key
        self._sign_in_url = sign_in_url
        self._app: firebase_admin.App | None = None
        self._cache: dict[str, tuple[str, float]] = {}
        self._lock = asyncio.Lock()
        self._http = httpx.AsyncClient(timeout=15.0)

    def initialize(self) -> None:
        if self._app is not None:
            return
        if not self._service_account_path:
            raise RuntimeError(
                "secrets/secrets_firebase.json must set firebase_sp_path to a "
                "service account JSON for the same Firebase project as backend2"
            )
        self._app = firebase_admin.initialize_app(
            credentials.Certificate(self._service_account_path), name=_APP_NAME
        )
        logger.info("Firebase Admin initialised")

    async def aclose(self) -> None:
        await self._http.aclose()

    async def verify(self, id_token: str) -> FirebaseUser:
        self.initialize()
        claims = await asyncio.to_thread(
            firebase_auth.verify_id_token,
            id_token,
            app=self._app,
            check_revoked=False,
        )
        return FirebaseUser(
            uid=claims["uid"],
            email=claims.get("email"),
            name=claims.get("name"),
        )

    async def id_token_for(self, uid: str) -> str:
        self.initialize()
        cached = self._cache.get(uid)
        if cached and cached[1] > time.time():
            return cached[0]
        async with self._lock:
            cached = self._cache.get(uid)
            if cached and cached[1] > time.time():
                return cached[0]
            custom_token = await asyncio.to_thread(
                firebase_auth.create_custom_token, uid, app=self._app
            )
            token, expires_in = await self._exchange_custom_token(custom_token)
            self._cache[uid] = (token, time.time() + max(expires_in - 120, 60))
            return token

    async def _exchange_custom_token(self, custom_token: bytes) -> tuple[str, int]:
        response = await self._http.post(
            self._sign_in_url,
            params={"key": self._web_api_key},
            json={"token": custom_token.decode("utf-8"), "returnSecureToken": True},
        )
        response.raise_for_status()
        body = response.json()
        return body["idToken"], int(body.get("expiresIn", 3600))
