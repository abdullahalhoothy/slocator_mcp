# Secrets

Copy this folder to `secrets/` in the repository root and fill it in. `secrets/`
is git-ignored.

| File | Contents |
|---|---|
| `secrets_firebase.json` | `firebase_api_key`, `google_client_id`, and `firebase_sp_path` naming the service account file |
| `secrets_mcp.json` | `signing_key` — generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `secret_service_account.json` | Firebase service account for the same project backend2 uses |

`secrets_firebase.json` and the service account have the same shape as backend2's
files, so they can be copied from `backend2/secrets/` unchanged.
