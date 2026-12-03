# S Locator MCP

Provider-agnostic [Model Context Protocol](https://modelcontextprotocol.io) server
that exposes S Locator location intelligence to Claude, ChatGPT, Codex, Cursor,
GitHub Copilot and any other MCP client.

One server, one tool contract, many clients. Provider differences are confined to
authentication and packaging.

## What it does

1. **OAuth 2.1 authorization server** — discovery metadata, dynamic client
   registration, PKCE (`S256`), RFC 8707 `resource` binding and RFC 9207 issuer
   identification. The same implementation serves Claude and ChatGPT.
2. **Identity bridge** — every authenticated user is mapped to their existing
   S Locator account. Downstream calls carry a freshly minted Firebase ID token,
   so `backend2` needs no changes: credits, layers, catalogs, billing and response
   encryption all keep working.
3. **Tool surface** — a small set of goal-shaped tools over `backend2`, with
   result shaping for MCP client size limits and transparent decryption of
   AES-256-GCM response envelopes.

## Deliverable: a Claude connector

The MCP server *is* the connector. Claude reaches remote MCP servers over HTTPS on
the standard port, so the URL must be `https://mcp.s-locator.com/mcp` with no
custom port — Claude rejects a URL that names one, and cannot reach private
networks or VPNs.

**Free / Pro / Max / Ultra** — Customize → Connectors → **Add** → **Add custom
connector**, then:

| Field | Value |
|---|---|
| Name | S Locator |
| MCP server URL | `https://mcp.s-locator.com/mcp` |
| Authentication | **Sign in now** |
| OAuth client | **Register automatically** (dynamic client registration) |

Then **Add**, **Connect**, and sign in with the S Locator account.

**Team / Enterprise** — an Owner adds it once under Organization settings →
Connectors (Add → Custom → Web); members then connect with their own account.

**Claude Code** — connectors added in claude.ai appear automatically; otherwise
`claude mcp add --transport http slocator https://mcp.s-locator.com/mcp`.

**ChatGPT** — add a custom MCP server with the same URL.

Two things this server does not do, both by design:

- **Client ID Metadata Documents** ("Use Claude's published identity"). The
  connector dialog's recommended option requires it, so pick **Register
  automatically** instead. FastMCP has the plumbing if this becomes worth adding.
- **Lazy authentication** ("Sign in when needed"). Every request is authenticated,
  so the user must sign in before the connector becomes usable.

A plugin package — the same URL plus a skill, for one-click install from a
marketplace — can be added later; nothing in the server depends on one.

## Status

Read-only v1 is implemented and tested: five tools, full OAuth flow, Firebase
bridge and deployment assets. Not yet deployed, and no write tools (deliberate —
ChatGPT consumer tiers are read-only).

## Costs

`analyze_area` and `find_places` run backend2's normal purchase logic, so they
consume the user's credits exactly as the web app does. Credit failures are
returned to the model as tool errors so it can report them rather than retry.

## Run locally

```powershell
uv sync
Copy-Item secrets.example secrets -Recurse      # then fill in the files
python -c "import secrets; print(secrets.token_urlsafe(48))"   # -> secrets_mcp.json
.\scripts\run-local.ps1
```

Settings come from `config.json`; credentials come from `secrets/`. Nothing is read
from the environment. Without `secrets/` the server still starts and serves discovery
documents; only sign-in and tool calls fail.

```bash
uv run pytest
uv run ruff check .
```

## Configuration

Two sources, mirroring `backend2`: `config.json` for non-secret settings and
`secrets/` for credentials. Nothing is read from the environment.

`config.json` — the important keys:

| Key | Purpose |
|---|---|
| `public_base_url` | Public origin, e.g. `https://mcp.s-locator.com`. Published in OAuth metadata. |
| `backend_url` | `backend2` base URL. |
| `port` | Listen port. |
| `state_store_url` | Leave empty for the in-memory store. Set to a Redis URL before running more than one replica. |
| `max_result_chars` | Tool result budget, default 30,000. |
| `scopes`, `allow_dynamic_registration`, `*_ttl_seconds` | OAuth behaviour. |
| `secrets_dir` | Secrets folder name, default `secrets`. |

`secrets/` — same shapes as `backend2/secrets/`:

| File | Purpose |
|---|---|
| `secrets_firebase.json` | `firebase_api_key`, `google_client_id`, `firebase_sp_path`. |
| `secrets_mcp.json` | `signing_key` — HS256 key for issued tokens. Required in production. |
| service account JSON | Named by `firebase_sp_path`; must be the same Firebase project as `backend2`. |

## How sign-in works

```
MCP client ──▶ /authorize ──▶ /login (served here)
                                   │  email+password / Google / phone OTP
                                   ▼  proxied to backend2, returns a Firebase ID token
                              /login/complete
                                   │  verify ID token, require an existing profile
                                   ▼
                              redirect back with code + iss
MCP client ──▶ /token ──▶ access + refresh token
```

Holding the browser's session token is never required: each backend call mints a
short-lived ID token for the uid and caches it until shortly before expiry.

## Validate before deploying

1. `curl` `/.well-known/oauth-protected-resource/mcp` and
   `/.well-known/oauth-authorization-server`; confirm `resource`, `S256` and
   `registration_endpoint`.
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
here.

The workflows (`s_locator/.github/workflows/deploy_dev.yml` and `deploy_prd.yml`)
follow the same pattern as every other service:

1. clone the repo into `slocator_mcp/` inside `/s_locator`
2. write `slocator_mcp/secrets/` from repository secrets, before the build, so the
   files are baked into the image
3. `sed` `config.json` for the environment (`public_base_url`, `backend_url`,
   `state_store_url`)
4. the existing `docker compose build --parallel` and `up -d` pick the service up

| Repository secret | Environment |
|---|---|
| `DEV_SECRET_MCP_SIGNING_KEY` | dev |
| `SECRET_MCP_SIGNING_KEY` | prod |

The signing key is the HS256 key for issued tokens; changing it invalidates every
token already issued.

OAuth state — dynamic client registrations, pending sign-ins, authorization codes —
lives in memory. A restart drops it, so connected users see a reconnect prompt and
re-authorize; that is accepted for now. It also means the service must run as a
**single replica**, since two containers would not share registrations. Set
`state_store_url` in `config.json` to a Redis URL before scaling out.

Production also needs a certificate before its vhost is installed. The single
nginx step deploys both vhosts and skips the MCP one until the certificate exists,
so a first deploy cannot disturb `app.s-locator.com`:

```bash
certbot --nginx -d mcp.s-locator.com
```

`Nginx/mcp.s-locator.com` in the main repository keeps `.well-known` at the domain
root and disables buffering on `/mcp`.

## Known gaps

- **Rate limiting**: sign-in proxies forward the caller's IP so `backend2`'s limits
  apply per person, but this service adds no limit of its own.
- **CIMD**: not advertised. ChatGPT and Claude both fall back to dynamic client
  registration, which is implemented.
- **OAuth state is in memory**: a restart or deploy drops dynamic client
  registrations, so connected users see a reconnect prompt. Accepted for now, and
  it means a single replica only; set `state_store_url` to a shared store first.
- **Long analyses**: territory optimisation and report generation will exceed
  client tool timeouts; they need the job/poll pattern before being exposed.
- **Revocation**: not supported. FastMCP's revoke handler requires a client
  secret that public DCR clients never have, so the endpoint is disabled rather
  than advertised as broken. Access tokens are short-lived and refresh tokens
  expire; a dedicated `/revoke` is a v2 item.
- **ChatGPT widget UI**: not implemented. The tools are data-only, which every
  client supports.

## Layout

```
src/slocator_mcp/
  app.py            ASGI assembly (auth routes + MCP mount)
  server.py         FastMCP instance and model instructions
  config_factory.py config.json + secrets/ loader
  store.py          Async OAuth state store (memory or Redis)
  shape.py          Tool result size shaping
  auth/             Authorization server, sign-in page, Firebase bridge
  backend/          backend2 HTTP client and envelope decryption
  tools/            MCP tool definitions
config.json         Non-secret settings
secrets.example/    Credential file templates (copy to secrets/)
scripts/            Local run helper
```
