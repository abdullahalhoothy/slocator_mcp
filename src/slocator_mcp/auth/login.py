"""Sign-in page and the endpoints behind it.

The page is served by this service and talks only to same-origin endpoints, which
proxy to backend2. That keeps every existing sign-in method working (email and
password, Google, phone OTP) without a CORS change and without touching the
existing frontend.

Tokens never leave the browser except as the credential for the exchange that
completes the OAuth flow.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from firebase_admin.auth import CertificateFetchError, InvalidIdTokenError
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from ..backend import BackendClient, BackendError
from ..config_factory import McpConfig
from ..log import get_logger
from .firebase import FirebaseIdentity
from .provider import SlocatorOAuthProvider

logger = get_logger(__name__)

_NO_STORE = {"Cache-Control": "no-store"}

# One stable device identity for every MCP sign-in. Devices are matched by this
# fingerprint, so a user connecting Claude, ChatGPT and Inspector shares a single
# slot instead of consuming the account's device limit once per client or network.
MCP_DEVICE_ID = "slocator-mcp"


def _append_query(url: str, params: dict[str, str]) -> str:
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True) + list(params.items())
    return urlunsplit(parts._replace(query=urlencode(query)))


def _client_headers(request: Request) -> dict[str, str]:
    headers: dict[str, str] = {}
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        headers["x-forwarded-for"] = forwarded.split(",")[0].strip()
    elif request.client:
        headers["x-forwarded-for"] = request.client.host
    agent = request.headers.get("user-agent")
    if agent:
        headers["user-agent"] = agent
    return headers


async def _proxy(
    request: Request, backend: BackendClient, path: str, body: dict[str, Any]
) -> Response:
    try:
        payload = await backend.call_anonymous(
            path, body, message="MCP sign-in", headers=_client_headers(request)
        )
    except BackendError as error:
        return JSONResponse(
            {"error": str(error)}, status_code=error.status_code, headers=_NO_STORE
        )
    return JSONResponse(payload, headers=_NO_STORE)


def register_login_routes(
    mcp,
    settings: McpConfig,
    provider: SlocatorOAuthProvider,
    identity: FirebaseIdentity,
    backend: BackendClient,
) -> None:
    @mcp.custom_route("/login", methods=["GET"])
    async def login_page(request: Request) -> Response:
        request_id = request.query_params.get("request", "")
        if not request_id or await provider.peek_login_request(request_id) is None:
            return HTMLResponse(
                _error_page(
                    "This sign-in link has expired. Return to your app and try again."
                ),
                status_code=400,
                headers=_NO_STORE,
            )
        return HTMLResponse(
            _render_page(
                request_id=request_id,
                title=settings.login_page_title,
                google_client_id=settings.google_client_id,
                device_name=settings.login_device_name,
            ),
            headers=_NO_STORE,
        )

    @mcp.custom_route("/login/password", methods=["POST"])
    async def login_password(request: Request) -> Response:
        body = await request.json()
        return await _proxy(
            request,
            backend,
            "/fastapi/login",
            {
                "email": body["email"],
                "password": body["password"],
                "device_id": MCP_DEVICE_ID,
                "device_name": settings.login_device_name,
                "os_name": "MCP",
                "source": "mcp",
            },
        )

    @mcp.custom_route("/login/google", methods=["POST"])
    async def login_google(request: Request) -> Response:
        body = await request.json()
        return await _proxy(
            request,
            backend,
            "/fastapi/google_login",
            {"credential": body["credential"], "source": "mcp"},
        )

    @mcp.custom_route("/login/otp/send", methods=["POST"])
    async def login_otp_send(request: Request) -> Response:
        body = await request.json()
        return await _proxy(
            request,
            backend,
            "/fastapi/sms_send_otp",
            {"phone_number": body["phone_number"], "channel": "sms"},
        )

    @mcp.custom_route("/login/otp/verify", methods=["POST"])
    async def login_otp_verify(request: Request) -> Response:
        body = await request.json()
        return await _proxy(
            request,
            backend,
            "/fastapi/sms_verify_otp",
            {"phone_number": body["phone_number"], "code": body["code"]},
        )

    @mcp.custom_route("/login/complete", methods=["POST"])
    async def login_complete(request: Request) -> Response:
        body = await request.json()
        request_id = body.get("request", "")

        # Peek first: a failed verification must not consume the pending
        # request, otherwise the user has to restart OAuth from their app.
        login_request = await provider.peek_login_request(request_id)
        if login_request is None:
            return JSONResponse(
                {"error": "This sign-in attempt expired. Start again from your app."},
                status_code=400,
                headers=_NO_STORE,
            )

        try:
            user = await identity.verify(body["id_token"])
        except InvalidIdTokenError:
            return JSONResponse(
                {"error": "That sign-in could not be verified. Please try again."},
                status_code=401,
                headers=_NO_STORE,
            )
        except CertificateFetchError:
            logger.warning("Could not fetch Firebase signing certificates")
            return JSONResponse(
                {"error": "Sign-in is temporarily unavailable. Try again shortly."},
                status_code=503,
                headers=_NO_STORE,
            )

        await provider.take_login_request(request_id)

        if not await backend.has_profile(user.uid, body["id_token"]):
            return JSONResponse(
                {
                    "error": (
                        "No S Locator profile is linked to this account. Create your "
                        "account at app.s-locator.com first, then connect again."
                    )
                },
                status_code=403,
                headers=_NO_STORE,
            )

        code = await provider.issue_authorization_code(
            login_request, subject=user.uid, email=user.email
        )
        params = {"code": code, "iss": provider.canonical_issuer}
        if login_request.get("state"):
            params["state"] = login_request["state"]
        redirect_to = _append_query(login_request["redirect_uri"], params)
        logger.info("Completed MCP sign-in for uid %s", user.uid)
        return JSONResponse({"redirect_to": redirect_to}, headers=_NO_STORE)


def _error_page(message: str) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign-in problem</title>
<style>body{{font-family:system-ui,sans-serif;background:#0b1220;color:#e6edf7;
display:grid;place-items:center;height:100vh;margin:0}}
.card{{background:#141d31;padding:32px;border-radius:14px;max-width:420px;
box-shadow:0 12px 32px rgba(0,0,0,.4)}}p{{line-height:1.5;color:#b6c2d9}}</style>
</head><body><div class="card"><h1>Can't continue</h1>
<p>{message}</p></div></body></html>"""


def _render_page(
    *, request_id: str, title: str, google_client_id: str, device_name: str
) -> str:
    google_block = (
        '<button type="button" class="secondary" id="google">Continue with Google</button>'
        if google_client_id
        else ""
    )
    return (
        _PAGE_TEMPLATE.replace("__TITLE__", title)
        .replace("__REQUEST_ID__", request_id)
        .replace("__GOOGLE_CLIENT_ID__", google_client_id)
        .replace("__DEVICE_NAME__", device_name)
        .replace("__GOOGLE_BLOCK__", google_block)
    )


_PAGE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<script src="https://accounts.google.com/gsi/client" async defer></script>
<style>
  :root { color-scheme: dark; }
  body { font-family: system-ui, -apple-system, Segoe UI, sans-serif; background:#0b1220;
         color:#e6edf7; margin:0; min-height:100vh; display:grid; place-items:center; }
  .card { width:min(420px, 92vw); background:#141d31; border:1px solid #23304a;
          border-radius:16px; padding:28px; box-shadow:0 18px 44px rgba(0,0,0,.45); }
  h1 { font-size:1.25rem; margin:0 0 6px; }
  p.sub { margin:0 0 20px; color:#96a5c0; font-size:.9rem; line-height:1.45; }
  .tabs { display:flex; gap:6px; margin-bottom:18px; }
  .tabs button { flex:1; background:#0e1729; color:#9fb0cc; border:1px solid #23304a;
                 padding:9px 6px; border-radius:9px; font-size:.82rem; cursor:pointer; }
  .tabs button[aria-selected="true"] { background:#1d4ed8; color:#fff; border-color:#1d4ed8; }
  label { display:block; font-size:.78rem; color:#96a5c0; margin:12px 0 6px; }
  input { width:100%; box-sizing:border-box; padding:11px 12px; border-radius:9px;
          border:1px solid #23304a; background:#0e1729; color:#e6edf7; font-size:.92rem; }
  button.primary { width:100%; margin-top:18px; padding:12px; border:0; border-radius:9px;
                   background:#1d4ed8; color:#fff; font-size:.95rem; font-weight:600; cursor:pointer; }
  button.secondary { width:100%; margin-top:10px; padding:11px; border-radius:9px;
                     border:1px solid #23304a; background:#0e1729; color:#c9d6ea; cursor:pointer; }
  button:disabled { opacity:.55; cursor:not-allowed; }
  .status { margin-top:16px; font-size:.84rem; min-height:1.2em; line-height:1.45; }
  .status.err { color:#fca5a5; } .status.ok { color:#86efac; }
  .hidden { display:none; }
</style>
</head>
<body>
<div class="card">
  <h1>__TITLE__</h1>
  <p class="sub">Sign in with your existing S Locator account. Your assistant will act
     with only the access you grant here.</p>

  <div class="tabs" role="tablist">
    <button type="button" role="tab" aria-selected="true" data-tab="password">Email</button>
    <button type="button" role="tab" aria-selected="false" data-tab="phone">Phone</button>
  </div>

  <form id="password-form">
    <label for="email">Email</label>
    <input id="email" type="email" autocomplete="username" required>
    <label for="password">Password</label>
    <input id="password" type="password" autocomplete="current-password" required>
    <button class="primary" type="submit">Sign in</button>
  </form>

  <form id="phone-form" class="hidden">
    <label for="phone">Phone number (with country code)</label>
    <input id="phone" type="tel" placeholder="+9665XXXXXXXX" required>
    <button class="primary" type="button" id="send-otp">Send code</button>
    <div id="otp-block" class="hidden">
      <label for="otp">Verification code</label>
      <input id="otp" type="text" inputmode="numeric" autocomplete="one-time-code" required>
      <button class="primary" type="button" id="verify-otp">Verify and continue</button>
    </div>
  </form>

  __GOOGLE_BLOCK__

  <div class="status" id="status" role="status"></div>
</div>

<script>
const REQUEST_ID = "__REQUEST_ID__";
const GOOGLE_CLIENT_ID = "__GOOGLE_CLIENT_ID__";
const DEVICE_NAME = "__DEVICE_NAME__";
const statusEl = document.getElementById("status");

function setStatus(text, kind) {
  statusEl.textContent = text || "";
  statusEl.className = "status" + (kind ? " " + kind : "");
}

function deviceId() {
  return "slocator-mcp";
}

async function postJson(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body)
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.error || payload.detail?.message || "Request failed (" + response.status + ")");
  }
  return payload;
}

async function complete(idToken) {
  if (!idToken) throw new Error("Sign-in did not return a token.");
  const result = await postJson("/login/complete", {request: REQUEST_ID, id_token: idToken});
  window.location.assign(result.redirect_to);
}

function tokenFrom(payload) {
  return payload.idToken || payload.id_token || (payload.data && (payload.data.idToken || payload.data.id_token));
}

document.querySelectorAll(".tabs button").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", String(b === button)));
    document.getElementById("password-form").classList.toggle("hidden", button.dataset.tab !== "password");
    document.getElementById("phone-form").classList.toggle("hidden", button.dataset.tab !== "phone");
    setStatus("");
  });
});

document.getElementById("password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  setStatus("Signing in\u2026");
  try {
    const payload = await postJson("/login/password", {
      email: document.getElementById("email").value.trim(),
      password: document.getElementById("password").value,
      device_id: deviceId(),
      device_name: DEVICE_NAME
    });
    await complete(tokenFrom(payload));
  } catch (error) {
    setStatus(error.message, "err");
  }
});

document.getElementById("send-otp").addEventListener("click", async () => {
  setStatus("Sending code\u2026");
  try {
    await postJson("/login/otp/send", {phone_number: document.getElementById("phone").value.trim()});
    document.getElementById("otp-block").classList.remove("hidden");
    setStatus("Code sent. Check your messages.", "ok");
  } catch (error) {
    setStatus(error.message, "err");
  }
});

document.getElementById("verify-otp").addEventListener("click", async () => {
  setStatus("Verifying\u2026");
  try {
    const payload = await postJson("/login/otp/verify", {
      phone_number: document.getElementById("phone").value.trim(),
      code: document.getElementById("otp").value.trim()
    });
    await complete(tokenFrom(payload));
  } catch (error) {
    setStatus(error.message, "err");
  }
});

if (GOOGLE_CLIENT_ID && window.google && window.google.accounts) {
  window.google.accounts.id.initialize({
    client_id: GOOGLE_CLIENT_ID,
    callback: async (response) => {
      setStatus("Signing in\u2026");
      try {
        const payload = await postJson("/login/google", {credential: response.credential});
        await complete(tokenFrom(payload));
      } catch (error) {
        setStatus(error.message, "err");
      }
    }
  });
  window.google.accounts.id.renderButton(
    document.getElementById("google"),
    {theme: "filled_blue", size: "large", width: 340}
  );
  document.getElementById("google").addEventListener("click", (event) => {
    if (!window.google) { event.preventDefault(); setStatus("Google sign-in is unavailable right now.", "err"); }
  });
}
</script>
</body>
</html>
"""
