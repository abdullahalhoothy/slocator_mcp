# S Locator MCP

Provider-agnostic [Model Context Protocol](https://modelcontextprotocol.io) server
that exposes S Locator location intelligence to Claude, ChatGPT, Codex, Cursor,
GitHub Copilot and any other MCP client.

One server, one tool contract, many clients. Provider differences are confined to
authentication and packaging.

## What it does

1. **Resource server only** — it accepts a bearer token and asks `auth-service`
   whether it is valid, then forwards that same token to `backend2`. There is no
   Firebase project, service account, signing key or Google certificate handling
   in this service; it only knows the authorization server's URL.
2. **One identity system** — the OAuth flow, sign-in page and token issuance live
   in `auth-service` (`/oauth/*` on the same origin), so MCP users are the users
   that already exist, with their credits, layers, catalogs and billing.
3. **Tool surface** — a small set of goal-shaped tools over `backend2`, with
   result shaping for MCP client size limits and transparent decryption of
   AES-256-GCM response envelopes.

Because the token is a normal Firebase ID token, it is **not** audience-bound to
the MCP URL: it carries the same authority as a web session. That is the accepted
trade-off for keeping one identity system and zero MCP credentials.

## Deliverable: a Claude connector

The MCP server *is* the connector. Claude reaches remote MCP servers over HTTPS on
the standard port, so the URL must be `https://mcp.s-locator.com/mcp` with no
custom port — Claude rejects a URL that names one, and cannot reach private
networks or VPNs.

**Claude (every plan)** — S Locator is listed in the Connectors directory:
Customize → Connectors → **S Locator** → **Connect to Claude** (or the listing at
`https://claude.ai/plugins/id/plugin_012guH2Ten3qx3Wq4s9ihsHu`), then sign in
with the S Locator account. No server URL or client ID to enter.

**Team / Enterprise** — an Owner adds it once under Organization settings →
Connectors; members then connect with their own account.

**Claude Code** — connectors added in claude.ai appear automatically; otherwise
`claude mcp add --transport http slocator https://mcp.s-locator.com/mcp`, then
sign in with `/mcp`.

**ChatGPT, Codex, Cursor, GitHub Copilot and other MCP clients** — add a remote
MCP server with the same URL and OAuth (dynamic client registration):

| Field | Value |
|---|---|
| Name | S Locator |
| MCP server URL | `https://mcp.s-locator.com/mcp` |
| Authentication | **OAuth 2.1** — sign in with the S Locator account |
| OAuth client | **Register automatically** (dynamic client registration) |

Two things this server does not do, both by design:

- **Client ID Metadata Documents** ("Use Claude's published identity"). The
  custom-connector dialog's recommended option requires it, so pick **Register
  automatically** instead. FastMCP has the plumbing if this becomes worth adding.
- **Lazy authentication** ("Sign in when needed"). Every request is authenticated,
  so the user must sign in before the connector becomes usable.

A plugin package — the same URL plus a skill, for one-click install from a
marketplace — can be added later; nothing in the server depends on one.

**Directory listing** — every tool declares a human-readable `title` and MCP
`annotations`. The nine lookup tools are `readOnlyHint: true`; `analyze_demographics`
and `analyze_real_estate` are `readOnlyHint: false` because a non-sample run
consumes the user's credits, so clients warn before calling them. Those hints
must stay truthful: directory review compares them against the tool descriptions.

## Status

Read-only v1 is implemented and tested: eleven tools, a resource server with no
credentials of its own, and the OAuth flow served by `auth-service`. It is listed
in Claude's Connectors directory. No write tools (deliberate — ChatGPT consumer
tiers are read-only).

## Costs

`analyze_demographics`, `analyze_real_estate` and the place-stat tools run
backend2's normal purchase logic, so they consume the user's credits exactly
as the web app does. Credit failures are returned to the model as tool errors
so it can report them rather than retry.

## Run locally

```powershell
uv sync
.\scripts\run-local.ps1
```

No credentials and no Firebase configuration are needed. Point
`authorization_server_url` at a running `auth-service`; token validation is a call
to its introspection endpoint. Without one, discovery still works but every tool
call is rejected.

```bash
uv run pytest
uv run ruff check .
```

## Configuration

One source, mirroring `backend2`: `config.json` at the project root. Nothing is
read from the environment and there is no secrets directory.

| Key | Purpose |
|---|---|
| `public_base_url` | This server's public origin; the resource URL is `<base>/mcp`. |
| `authorization_server_url` | `auth-service`; also where tokens are introspected. |
| `backend_url` | `backend2` base URL. |
| `website_url` | Marketing site advertised in `serverInfo` and directory listings. |
| `app_base_url` | Product web app; supplies the logo shown on the `/docs` page. |
| `port` | Listen port. |
| `max_result_chars` | Tool result budget, default 30,000. |
| `scopes` | Advertised scopes, default `mcp:read`. |

## How authentication works

```
MCP client ──▶ 401 + resource_metadata  ──▶ /.well-known/oauth-protected-resource/mcp
MCP client ──▶ auth-service: /oauth/authorize ──▶ /oauth/login (sign-in page)
                                                     │  /auth/login or /auth/google-login
                                                     ▼  → Firebase ID token
                                              /oauth/login/complete
                                                     ▼  redirect with code + iss
MCP client ──▶ auth-service: /oauth/token ──▶ {access_token, refresh_token}
MCP client ──▶ here: /mcp  (Bearer <access token>)
                          │ auth-service: /oauth/introspect  (cached ~60s)
                          └─ forward the same token to backend2
```

This server never validates a token itself and never stores one; it asks
`auth-service`, which is the only component that understands identity. Refresh is
handled by `auth-service` (`/oauth/token`, `grant_type=refresh_token`), which wraps
Firebase's own refresh endpoint.

## Documentation

`docs/mcp-connector.md` is the connector guide, and this service renders it at
`/docs` so publishing documentation never depends on another repository's deploy.
The page is generated once at startup: edit the markdown, redeploy, done. The
markdown keeps a YAML header for other tools; the renderer strips it. The page is
branded like the connector sign-in page (same palette, card and typeface) and
takes its logo from `app_base_url`.

`service_documentation_url` in `config.json` may override the published location.
Left empty, it resolves to `<public_base_url>/docs`, which is what the protected
resource metadata advertises.

The privacy policy and terms of service are product-level pages on the marketing
site (`www.s-locator.com/en/privacy` and `/en/terms`), not part of this service.

## Validate before deploying

1. `curl` `/.well-known/oauth-protected-resource/mcp` and
   `/.well-known/oauth-authorization-server`; confirm `resource`, `S256` and
   `registration_endpoint`.
2. `curl` `/docs` and confirm real HTML comes back without a token.
2. Confirm an anonymous `POST /mcp` returns `401` with a `WWW-Authenticate`
   header containing `resource_metadata=`.
3. Run the [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector)
   against the server and complete the OAuth flow there first.
4. Claude Code: `claude mcp add --transport http slocator <url>`, then `/mcp` to
   check the connection.
5. ChatGPT: register the server as a custom MCP app and complete the tool scan.

## Deployment

Declared in the main stack: `s_locator/docker-compose.yml` builds this repo as the
`mcp-server` service (`context: ./slocator_mcp`) on `myinternalnetwork`, so
`backend2` resolves as `http://middle_api:8000`. There is no separate compose file
here. The service depends on `middle_api` and `auth-service`.

The workflows (`s_locator/.github/workflows/deploy_dev.yml` and `deploy_prd.yml`)
follow the same pattern as every other service:

1. clone the repo into `slocator_mcp/` inside `/s_locator`
2. `sed` `config.json` for the environment: `public_base_url`,
   `authorization_server_url`, `backend_url`
3. the existing `docker compose build --parallel` and `up -d` pick the service up

**No repository secrets are needed.** There is nothing to provision: no signing
key, no service account, no Firebase project id, no shared state. The OAuth
settings that used to live here are configured on `auth-service` instead:

| Where | Setting |
|---|---|
| `auth_service/app/config_factory.py` | `public_base_url` (issuer) and `mcp_resource_url` |

Production needs a certificate before its vhost is installed. The single nginx
step deploys both vhosts and skips the MCP one until the certificate exists, so a
first deploy cannot disturb `app.s-locator.com`:

```bash
certbot --nginx -d mcp.s-locator.com
```

`Nginx/mcp.s-locator.com` in the main repository sends `/oauth/*` and the
authorization-server discovery document to `auth-service:8083`, and `/mcp`, its
protected-resource metadata and `/healthz` here.

## Known gaps

- **Audience binding**: the access token is a Firebase ID token, so it is valid
  anywhere that trusts the project rather than only at the MCP endpoint. This was
  chosen deliberately so the platform keeps one identity system.
- **Sign-in methods**: the connector page offers what `auth-service` supports —
  email/password and Google. Phone OTP lives in `backend2`'s account of the
  platform and is not exposed there.
- **Rate limiting**: `auth-service` applies its own limits to `/auth/*`, but the
  OAuth endpoints themselves add none.
- **Long analyses**: territory optimisation and report generation will exceed
  client tool timeouts; they need the job/poll pattern before being exposed.
- **Revocation**: no `/revoke` endpoint. Access tokens expire in an hour and
  refresh tokens expire with Firebase's own policy.
- **ChatGPT widget UI**: not implemented. The tools are data-only, which every
  client supports.

## Layout

```
src/slocator_mcp/
  app.py            ASGI assembly (MCP mount, docs and health check)
  server.py         FastMCP instance and model instructions
  docs.py           Renders docs/mcp-connector.md at /docs
  config_factory.py config.json loader
  shape.py          Tool result size shaping
  auth/             Token introspection client (no Firebase knowledge)
  backend/          backend2 HTTP client and envelope decryption
  tools/            MCP tool definitions
docs/               Connector guide, the source of the /docs page
config.json         Non-secret settings
scripts/            Local run helper
```
