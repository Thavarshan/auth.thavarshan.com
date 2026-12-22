# Usage Guide

This guide covers local development, configuration, deployment, client
integration, operations, and troubleshooting for `auth.thavarshan.com`.

For the endpoint-by-endpoint contract, see the [API Reference](api.md).

## Contents

- [Overview](#overview)
- [Prerequisites](#prerequisites)
- [Local development](#local-development)
- [Environment variables](#environment-variables)
- [Generating an Ed25519 key](#generating-an-ed25519-key)
- [D1 setup and migrations](#d1-setup-and-migrations)
- [Running the service locally](#running-the-service-locally)
- [Client integration](#client-integration)
- [Email verification](#email-verification)
- [Inviting users](#inviting-users)
- [Role assignment](#role-assignment)
- [Email address changes](#email-address-changes)
- [Password changes](#password-changes)
- [Token lifecycle](#token-lifecycle)
- [CORS](#cors)
- [Rate limiting](#rate-limiting)
- [Secrets and key rotation](#secrets-and-key-rotation)
- [Testing and quality checks](#testing-and-quality-checks)
- [Production deployment](#production-deployment)
- [Operations](#operations)
- [Known limitations](#known-limitations)
- [Security notes](#security-notes)
- [Troubleshooting](#troubleshooting)

## Overview

The service is a Python 3.13 FastAPI application deployed as a Cloudflare
Python Worker. It provides:

- User registration with email verification.
- Argon2id password hashing and verification through Argonaut.
- Ed25519-signed JWT access tokens.
- Rotating opaque refresh tokens.
- Session logout and logout-all.
- Self-service profile updates and account deletion.
- Public JWKS for local token verification.
- D1 persistence with direct prepared statements.

The service does not use an ORM, Redis, a queue, or Docker. Persistence and
email delivery sit behind repository and email protocols.

## Prerequisites

- Python 3.13 or newer.
- [uv](https://docs.astral.sh/uv/).
- Node.js and npm. `pywrangler` invokes Wrangler through `npx`.
- A Cloudflare account with Workers and D1 access.
- A Resend account and verified sender for production email.
- A frontend route that can receive the email verification link and call the
  verification API.

## Local development

1. Install dependencies:

   ```bash
   uv sync --all-groups
   ```

2. Create local environment variables:

   ```bash
   cp .env.example .env
   ```

3. Generate an Ed25519 private key and set `JWT_PRIVATE_KEY` in `.env`.
   See [Generating an Ed25519 key](#generating-an-ed25519-key).

4. Vendor Worker dependencies:

   ```bash
   uv run pywrangler sync
   ```

   This creates `python_modules/`, `.venv-workers/`, and `pylock.toml`.
   These are generated artifacts and are ignored by Git.

5. Apply migrations to the local D1 database:

   ```bash
   uv run pywrangler d1 migrations apply auth-thavarshan-com --local
   ```

6. Start the Worker:

   ```bash
   uv run pywrangler dev
   ```

7. Verify:

   ```bash
   curl http://127.0.0.1:8787/health
   ```

   Expected response:

   ```json
   {"status":"ok"}
   ```

The local D1 state is stored under `.wrangler/state/v3/d1`.

## Environment variables

Wrangler loads `.env` automatically during local development. Production
values must be set as Worker secrets with `pywrangler secret put`.

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `ENVIRONMENT` | No | `production` | `development`, `local`, or `test` enables development email behavior. |
| `AUTH_ISSUER` | No | `https://auth.thavarshan.com` | JWT issuer. |
| `AUTH_AUDIENCE` | No | `auth.thavarshan.com` | JWT audience. |
| `CORS_ALLOW_ORIGINS` | No | empty | Comma-separated exact browser origins. Empty means deny all browser origins. |
| `JWT_PRIVATE_KEY` | Yes | none | Base64 raw 32-byte Ed25519 seed or PEM PKCS#8 private key. |
| `JWT_ACTIVE_KID` | No | derived | Key ID used for new JWTs. |
| `JWT_ADDITIONAL_PUBLIC_KEYS` | No | none | JSON object of `kid` to base64 raw or PEM Ed25519 public key. |
| `ARGONAUT_URL` | No | `https://argonaut.thavarshan.com` | Argonaut service base URL. |
| `ARGONAUT_HMAC_SECRET` | Yes | none | Shared secret (at least 32 UTF-8 bytes) for signed password-hashing requests. Store it as a Worker secret. |
| `RESEND_API_KEY` | Production | none | Resend API key. |
| `EMAIL_FROM` | Production | none | Verified Resend sender address. |
| `EMAIL_VERIFICATION_URL` | No | `https://auth.thavarshan.com/verify-email` | Frontend route that receives `?token=...`. The API does not serve this page. |
| `EMAIL_CHANGE_VERIFICATION_URL` | No | `https://auth.thavarshan.com/change-email` | Frontend route that receives the email-change `?token=...`. |
| `INVITATION_SETUP_URL` | No | `https://auth.thavarshan.com/setup-password` | Frontend route that receives the invitation setup `?token=...`. |

Development mode is selected when `ENVIRONMENT` is `development`, `local`, or
`test`. In development mode, the service logs verification and invitation
setup URLs instead of sending email. The related `email_*_sent` response
fields are `false`.

Password hashing and verification require Argonaut to be reachable and
`ARGONAUT_HMAC_SECRET` to match its configured secret. Auth endpoints fail
closed with `503 password_service_unavailable` if the service is unavailable.
The `/ready` endpoint includes a `password_hasher` dependency check. For local
Worker development, configure the Argonaut deployment or run a local instance
and set `ARGONAUT_URL` and `ARGONAUT_HMAC_SECRET`.

In production, missing `RESEND_API_KEY` or `EMAIL_FROM` fails closed. A
registration or invitation attempt returns `503 email_delivery_failed` and the
created user is rolled back.

## Generating an Ed25519 key

Generate a base64 raw 32-byte seed:

```bash
uv run python - <<'PY'
import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

key = Ed25519PrivateKey.generate()
seed = key.private_bytes(
    serialization.Encoding.Raw,
    serialization.PrivateFormat.Raw,
    serialization.NoEncryption(),
)
print(base64.b64encode(seed).decode())
PY
```

Set the output as `JWT_PRIVATE_KEY`. A PEM PKCS#8 Ed25519 private key is also
accepted.

The public key is derived automatically. The active key ID is derived from the
SHA-256 of the public key unless `JWT_ACTIVE_KID` is set. The public key is
published at `GET /.well-known/jwks.json`.

## D1 setup and migrations

The binding is `DB` and the database name is `auth-thavarshan-com`.

### Local

```bash
uv run pywrangler d1 migrations apply auth-thavarshan-com --local
```

### Remote

1. Create the database:

   ```bash
   uv run pywrangler d1 create auth-thavarshan-com
   ```

2. Replace `database_id` in `wrangler.jsonc` with the ID returned by the
   create command.

3. Apply migrations:

   ```bash
   uv run pywrangler d1 migrations apply auth-thavarshan-com --remote
   ```

### Schema

- `users`: UUID primary key, names, unique email, phone, Argon2id hash,
  optional date of birth, active flag, admin flag, verification/login
  timestamps.
- `sessions`: UUID primary key, user foreign key, unique SHA-256 refresh-token
  hash, session family ID, expiry, revocation, replacement session ID.
- `email_verification_tokens`: UUID primary key, user foreign key, unique
  SHA-256 token hash, expiry, used timestamp.

Foreign keys are enabled. User deletion cascades to sessions and verification
tokens. Admin accounts are protected by triggers from deletion, deactivation,
and demotion.

## Running the service locally

Start the Worker:

```bash
uv run pywrangler dev
```

By default Wrangler serves on `http://127.0.0.1:8787`. To use another port:

```bash
uv run pywrangler dev --port 8788
```

Useful local checks:

```bash
curl http://127.0.0.1:8787/health
curl http://127.0.0.1:8787/.well-known/jwks.json
```

If `.env` is missing, JWT-dependent endpoints fail with a server error.
The health endpoint does not require the JWT key.

## Client integration

The examples below use `fetch`. The same contract applies to any HTTP client.

### Register

```ts
const API = "https://auth.thavarshan.com";

async function register(input: {
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  password: string;
  dateOfBirth?: string;
}) {
  const response = await fetch(`${API}/v1/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      first_name: input.firstName,
      last_name: input.lastName,
      email: input.email,
      phone: input.phone,
      password: input.password,
      date_of_birth: input.dateOfBirth,
    }),
  });

  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.code ?? "register_failed");
  return body;
}
```

Registration does not log the user in. The user must verify their email, then
log in.

### Verify email

The verification email contains a URL with a `token` query parameter. The
frontend must read that token and call the API:

```ts
async function verifyEmail(token: string) {
  const response = await fetch(`${API}/v1/verify-email`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });

  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.code ?? "verify_failed");
  return body;
}
```

After success, redirect the user to the login page.

### Login

```ts
async function login(email: string, password: string) {
  const response = await fetch(`${API}/v1/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });

  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.code ?? "login_failed");
  return body as {
    access_token: string;
    refresh_token: string;
    token_type: "Bearer";
    expires_in: number;
  };
}
```

Store the refresh token in secure storage appropriate for your client. Avoid
exposing refresh tokens to untrusted scripts. Access tokens are short-lived
and can be kept in memory.

### Authenticated requests

```ts
async function getMe(accessToken: string) {
  const response = await fetch(`${API}/v1/me`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });

  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.code ?? "request_failed");
  return body;
}
```

### Refresh

Refresh tokens are single-use. Serialize refresh calls in the client.
Do not send concurrent requests with one refresh token.
The service treats reuse as a replay and revokes the session family.

```ts
async function refresh(refreshToken: string) {
  const response = await fetch(`${API}/v1/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });

  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.code ?? "refresh_failed");
  return body;
}
```

Recommended client behavior:

1. Use a single in-flight refresh promise for all callers.
2. Replace both access and refresh tokens with the response.
3. If refresh returns `401 invalid_refresh_token`, clear the session and send
   the user to login.
4. Do not retry a failed refresh with the same token.

### Logout

```ts
async function logout(refreshToken: string) {
  await fetch(`${API}/v1/logout`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
}
```

Logout is idempotent and returns `204` for unknown or already revoked tokens.

### Logout all sessions

```ts
async function logoutAll(accessToken: string) {
  await fetch(`${API}/v1/logout-all`, {
    method: "POST",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
}
```

This revokes refresh sessions. Existing access tokens remain valid until they
expire.

### Profile update

```ts
async function updateProfile(
  accessToken: string,
  updates: {
    first_name?: string;
    last_name?: string;
    phone?: string;
    date_of_birth?: string | null;
  },
) {
  const response = await fetch(`${API}/v1/me`, {
    method: "PATCH",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(updates),
  });

  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.code ?? "update_failed");
  return body;
}
```

Only `first_name`, `last_name`, `phone`, and `date_of_birth` are mutable.
Send `date_of_birth: null` to clear it. Email, password, active status, and
admin status are not mutable through this endpoint.

### Delete account

```ts
async function deleteAccount(accessToken: string) {
  const response = await fetch(`${API}/v1/me`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${accessToken}` },
  });

  if (!response.ok) {
    const body = await response.json();
    throw new Error(body.error?.code ?? "delete_failed");
  }
}
```

Deletion is permanent and cascades to sessions and verification tokens. Clear
local tokens after a successful `204`. Permanent admin accounts return
`403 admin_protected` and cannot be deleted.

## Email verification

1. The user registers.
2. The service creates an unverified user and a single-use verification token.
3. The service sends a link to `EMAIL_VERIFICATION_URL?token=...`.
4. The frontend extracts `token` and calls `POST /v1/verify-email`.
5. The service marks the user verified and consumes the token.
6. The user can log in.

Verification tokens expire after 24 hours and are stored as SHA-256 hashes.
A successful verification marks every unused verification token for that user
as used.

Version 1 has no resend-verification endpoint.
If a user loses the email, an operator must issue a new token through an
operational process. Otherwise, the user must use a different email address.

Development mode logs the verification URL and does not send email. Never use
development mode in production.

## Inviting users

An administrator can create an invited account with `POST /v1/invitations`.
The request includes the user's name, email, and phone number.
The API emails a one-time password setup link that expires after 72 hours.
The account has no usable password until the invitee follows the link.
The invitee chooses one at `POST /v1/password/setup`.
That step also verifies the email address.

Administrators can resend with `POST /v1/invitations/{id}/resend`. Each resend
replaces the previous token, and resending is refused after setup. Only SHA-256
token hashes are stored. All invitation creation, resend, and setup attempts
share the per-IP invitation rate limit.

## Role assignment

Roles are consumer-defined labels, not a built-in permission catalog.
An administrator can replace a user's full role list with
`PUT /v1/users/{user_id}/roles`. `/v1/me` and the `roles` access-token claim
return the list. New tokens, including refreshed tokens, contain roles
as they existed at issuance. Treat older tokens as having no roles.

Changing roles increments the user's token version.
This service rejects previously issued access tokens on their next check.
Consumers that verify JWT signatures offline should use `/v1/introspect`
when they need immediate revocation.
Otherwise, the old role snapshot remains usable until the 15-minute token expires.
Role changes do not revoke refresh sessions.
Refresh requests issue a token with the current roles.

## Administrative user management

Users with `is_admin: true` can manage user accounts through the admin API.
They can list users with `GET /v1/users` or retrieve one by ID.
They can update profile fields and activation state.
They can delete non-admin accounts.
Listing uses ascending user-ID cursor pagination. The default `limit` is 20.
The maximum is 100. Pass `next_cursor` to continue.
An optional `email` parameter filters exact, case-insensitive matches.

Deactivation blocks login and refresh immediately and invalidates existing
access tokens through the user's token version. Permanent admin accounts
cannot be deactivated or deleted. See the
[API reference](api.md#admin-user-management) for request fields and errors.

## Email address changes

1. The authenticated client calls `POST /v1/me/email` with `new_email` and the
   account's current `password`.
2. The service checks address uniqueness.
   It sends a confirmation link to the new address and a security notice
   to the current address.
3. The current email remains active while confirmation is pending. A later
   request replaces the prior pending request and invalidates its token.
4. The frontend receives the token at `EMAIL_CHANGE_VERIFICATION_URL` and
   calls `POST /v1/me/email/confirm` with `{"token":"..."}`. No bearer token is
   required for this endpoint.
5. The service rechecks uniqueness and atomically consumes the token, changes
   the account email, and sets `email_verified_at`.

Email-change tokens are single-use, expire after 24 hours, and are stored only
as SHA-256 hashes. If the requested address is claimed before confirmation,
confirmation returns `409 email_in_use` and preserves the existing email.

## Password changes

An authenticated client can call `POST /v1/me/password` with
`current_password` and `new_password`. The current password is verified and
the new password must meet the same strength policy as registration. Invalid
current-password attempts return the generic `401 invalid_credentials` error
and count against login rate limits.

On success, the service stores the new Argon2id password hash.
It revokes every refresh session and bumps the token version.
This invalidates all access tokens, including the token used for the request.
The client must sign in again.
The service sends a best-effort security email to the current address.

```bash
curl -X POST https://auth.thavarshan.com/v1/me/password \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d "{\"current_password\":\"$CURRENT_PASSWORD\",\"new_password\":\"$NEW_PASSWORD\"}"
```

## Token lifecycle

| Token | Format | Lifetime | Storage |
| --- | --- | --- | --- |
| Access | JWT, EdDSA/Ed25519 | 15 minutes | Client memory |
| Refresh | Opaque random string | 30 days | SHA-256 hash in D1 |
| Email verification | Opaque random string | 24 hours | SHA-256 hash in D1 |
| Email change | Opaque random string | 24 hours | SHA-256 hash in D1 |

Access token claims:

- `sub`: user UUID.
- `iss`: configured issuer.
- `aud`: configured audience.
- `iat`: issued-at Unix timestamp.
- `exp`: expiry Unix timestamp.
- `jti`: random UUID.
- `ver`: token version used for revocation checks.
- `roles`: role names assigned at issuance (empty when no roles are assigned).

The JWT header includes `kid`. Access tokens contain no name, email, phone, or
date of birth.

This service checks the token version against D1 for authenticated requests.
Logout-all, password changes, and deactivation bump that version and invalidate
outstanding access tokens on their next check. Role changes also bump the
version. Single-session logout only revokes the corresponding refresh session.
Consumers that verify JWT signatures without checking revocation state should
use `/v1/introspect` for a definitive answer.

## CORS

CORS is deny-by-default. Set exact origins:

```text
CORS_ALLOW_ORIGINS=https://app.thavarshan.com,https://admin.thavarshan.com
```

Do not use `*` for production browser clients. Preflight requests return `204`.
Allowed origins receive `Access-Control-Allow-Origin`, allowed headers
(`Authorization, Content-Type`), allowed methods
(`GET, POST, PATCH, DELETE, OPTIONS`), and a 10-minute preflight cache.

The API does not use cookies or `Access-Control-Allow-Credentials`. Send
tokens with the `Authorization` header and JSON request bodies.

## Rate limiting

Application-level fixed-window limits use atomic D1 counters.
They protect login, registration, refresh, email verification,
invitation creation and resend, and password setup.
The service applies limits per client IP and, when available,
per normalized email.
Repeated login failures also lock the account temporarily.
Exceeding a limit returns `429 rate_limited` with `Retry-After`.
See the [API Reference](api.md#rate-limiting) for defaults and overrides.

Cloudflare supplies the client IP in `CF-Connecting-IP`.
The API ignores client-supplied forwarding headers.
Cloudflare WAF rules can provide another defense.
Application limits do not depend on WAF rules for brute-force protection.

## Secrets and key rotation

Set Worker secrets:

```bash
uv run pywrangler secret put JWT_PRIVATE_KEY
uv run pywrangler secret put RESEND_API_KEY
uv run pywrangler secret put EMAIL_FROM
```

Set non-secret configuration as Worker variables or secrets, for example:

```bash
uv run pywrangler secret put CORS_ALLOW_ORIGINS
uv run pywrangler secret put EMAIL_VERIFICATION_URL
```

### Rotating JWT keys

1. Generate a new Ed25519 key pair.
2. Add the old public key to `JWT_ADDITIONAL_PUBLIC_KEYS` under its old `kid`.
3. Set `JWT_PRIVATE_KEY` to the new private key.
4. Set `JWT_ACTIVE_KID` to the new key ID.
5. Deploy.
6. Wait at least 15 minutes for old access tokens to expire.
7. Remove the old public key from `JWT_ADDITIONAL_PUBLIC_KEYS` and redeploy.

`JWT_ADDITIONAL_PUBLIC_KEYS` format:

```json
{
  "old-key-id": "base64-raw-ed25519-public-key",
  "another-key-id": "-----BEGIN PUBLIC KEY-----\n...\n-----END PUBLIC KEY-----"
}
```

## Testing and quality checks

Run all checks:

```bash
make check
```

Or individually:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
```

Tests use real SQLite through a local D1-compatible adapter. Email delivery is
monkeypatched by default; email boundary tests exercise the real implementation
paths.

Current local results:

- `233 passed`
- Coverage `91.44%` against a required minimum of `90%`
- Ruff lint and format checks pass
- Pyright reports `0 errors`

CI runs on pushes and pull requests to `main`:

- Locked dependency install.
- Ruff lint and format check.
- Pyright.
- Pytest with coverage.
- A Worker smoke test that runs `pywrangler sync` and checks `GET /health`.
- A `ci-gate` job that succeeds only when every check above passes.

On pushes to `main`, a `deploy-check` job verifies the Cloudflare secrets and
then the `deploy` job runs only after `ci-gate` succeeds. Pull requests never
deploy.

## Production deployment

1. Create the D1 database and set the real `database_id` in `wrangler.jsonc`.
2. Apply remote migrations.
3. Set required secrets:
   - `JWT_PRIVATE_KEY`
   - `RESEND_API_KEY`
   - `EMAIL_FROM`
4. Set optional configuration:
   - `CORS_ALLOW_ORIGINS`
   - `EMAIL_VERIFICATION_URL`
   - `EMAIL_CHANGE_VERIFICATION_URL`
   - `INVITATION_SETUP_URL`
   - `JWT_ACTIVE_KID`
   - `JWT_ADDITIONAL_PUBLIC_KEYS`
5. Confirm the custom domain route and Cloudflare zone.
6. Optionally configure WAF rate limiting as an outer layer (the
   application enforces its own per-IP/per-email limits).
7. Deploy:

   ```bash
   uv run pywrangler deploy
   ```

8. Verify:

   ```bash
   curl https://auth.thavarshan.com/health
   curl https://auth.thavarshan.com/.well-known/jwks.json
   ```

Do not deploy with a placeholder D1 ID, missing JWT key, or missing production
email configuration.

### CI deployment

The `deploy` job in `.github/workflows/ci.yml` deploys production from GitHub
and records each run in the repository's Deployments and `production`
environment.

Add this repository secret first:

- `CLOUDFLARE_API_TOKEN`: API token with Workers Scripts:Edit, D1:Edit, Workers Routes:Edit, Zone:Read, and DNS:Edit for `thavarshan.com`.

Set this `production` environment variable:

- `CLOUDFLARE_ACCOUNT_ID`: the Cloudflare account that owns the Worker and D1
  database. This is an identifier, not a secret.

On every push to `main`, or when manually dispatched from the Actions tab for
`main`, the workflow:

1. Runs all CI checks.
2. Fails the `ci-gate` job if any check fails.
3. Checks for the API token and production account ID.
4. Checks out the approved commit.
5. Installs Python, Node, and locked dependencies.
6. Runs `pywrangler sync`.
7. Applies remote D1 migrations.
8. Deploys with `pywrangler deploy`.
9. Polls `/health` until it returns `200` or fails after 60 seconds.

The deploy job targets the `production` environment, so GitHub records a
deployment and its status. Add required reviewers to that environment if
production changes should require approval. If `CLOUDFLARE_API_TOKEN` is not
configured, deployment is skipped with a warning and CI still passes. The
manual `pywrangler deploy` path remains available for break-glass deployments.

### Production checklist

- [ ] D1 database created and `database_id` updated.
- [ ] Remote migration applied.
- [ ] `JWT_PRIVATE_KEY` set and backed up securely.
- [ ] `ARGONAUT_HMAC_SECRET` set as a Worker secret and matches Argonaut.
- [ ] `RESEND_API_KEY` and `EMAIL_FROM` set.
- [ ] Resend sender domain verified.
- [ ] `EMAIL_VERIFICATION_URL` points to a real frontend route.
- [ ] `EMAIL_CHANGE_VERIFICATION_URL` points to a real frontend route.
- [ ] `CORS_ALLOW_ORIGINS` contains exact production origins.
- [ ] WAF rate limits configured (optional outer layer).
- [ ] Custom domain resolves over HTTPS.
- [ ] `/health` returns `200`.
- [ ] `/.well-known/jwks.json` returns the expected key.
- [ ] Registration, verification, login, refresh, logout, and `/me` tested.
- [ ] Logs checked for unexpected errors.
- [ ] Access-token TTL and refresh-token TTL accepted by clients.
- [ ] `CLOUDFLARE_API_TOKEN` repository secret set.
- [ ] `CLOUDFLARE_ACCOUNT_ID` production environment variable set.
- [ ] `production` GitHub Environment configured with required reviewers.
- [ ] Permanent admin seeded with `scripts/seed_admin.py`.

## Admin seeding

`scripts/seed_admin.py` creates or updates a permanent admin account. It reads
credentials from environment variables, asks Argonaut to hash the password,
and upserts the account into D1. Set `ARGONAUT_HMAC_SECRET` before running it.
Never commit admin credentials.

```bash
export ADMIN_EMAIL="admin@example.com"
export ADMIN_PASSWORD="use-a-strong-password"
export ADMIN_FIRST_NAME="Admin"
export ADMIN_LAST_NAME="User"
export ADMIN_PHONE="+15555550123"
# Export the same 32+ byte UTF-8 secret configured on Argonaut.
export ARGONAUT_HMAC_SECRET="..."

uv run python scripts/seed_admin.py --remote
```

The seeded account is active and email-verified.
Database triggers prevent deletion, deactivation, and demotion.
Re-running the script updates the password and profile without creating
a duplicate account.
The script checks the password against the registration policy.
It prints a warning for weak passwords but still seeds the account.

## Operations

### Health

`GET /health` is a liveness check. It does not query dependencies.
`GET /ready` checks D1, Argonaut availability, and production email
configuration.
It returns `503` when either check fails.

### Webhooks

Set comma-separated `WEBHOOK_URLS` to receive signed lifecycle events.
Types include `user.created`, `user.verified`, `user.updated`,
`user.deleted`, and `session.revoked`.
D1 queues deliveries in `webhook_deliveries`.
The per-minute cron trigger sends them with exponential backoff.
It marks a delivery dead after eight attempts.
Inspect pending or dead deliveries with:

```bash
uv run pywrangler d1 execute auth-thavarshan-com --remote \
  --command "SELECT event_type, status, attempts, next_attempt_at, last_error FROM webhook_deliveries WHERE status != 'delivered' ORDER BY created_at"
```

Verify signatures with the public key selected by `kid` from
`/.well-known/jwks.json` over `"<timestamp>.<body>"`; dedupe on the
payload `id`. See the [API Reference](api.md#webhooks).

### JWKS

`GET /.well-known/jwks.json` returns the active and additional public keys.
It is cached for 5 minutes.

### Logs

Use Cloudflare observability and `wrangler tail` for production logs.
Do not log passwords, JWTs, refresh tokens, or verification tokens.
Development mode logs verification URLs. Production mode does not.
Named structured events report security outcomes.
Examples include `auth.login_failed`, `auth.refresh_reuse_detected`,
and `email.delivery_failed`.
See the [API Reference](api.md#observability) for more events.
Use these events to count and alert on failed logins and token reuse.

### D1 inspection

Use Wrangler D1 commands for read-only inspection:

```bash
uv run pywrangler d1 execute auth-thavarshan-com --remote \
  --command "SELECT COUNT(*) AS users FROM users;"
```

Be careful with writes in production.

### Backups

Wrangler can export and import D1 data.
Establish a backup schedule before storing real user data.
Protect the JWT private key and Resend API key.
Store them in a password manager or secret manager.

## Known limitations

The following are intentionally out of scope for v1:

- Password reset.
- Resend email verification endpoint.
- SMS or phone verification.
- MFA/TOTP.
- OAuth or social login.
- Admin/user-management API beyond invitation creation and resend.
- Pagination or bulk user listing.
- Idempotency keys.
- OpenAPI/Swagger UI. API documentation is this document and the
  [API Reference](api.md).

## Security notes

- Passwords use Argonaut for Argon2id hashing and verification with
  `time_cost=2`, `memory_cost=19456`, `parallelism=1`, and a 32-byte hash.
- Unknown-account login asks Argonaut to run its dummy verification path.
- JWT verification restricts algorithms to EdDSA and validates issuer,
  audience, expiry, and required claims.
- Responses include HSTS, CSP, referrer policy, content-type sniffing
  protection, and frame denial headers.
- Request bodies are limited to 16 KiB.
- FastAPI docs, Redoc, and OpenAPI are disabled.
- CORS is deny-by-default.
- Secrets must be stored as Worker secrets, not in `wrangler.jsonc` or source.

### Cloudflare startup

Password derivation runs in Argonaut rather than inside the Worker, avoiding
the Worker CPU limit for Argon2id. Authentication fails closed if Argonaut is
unavailable; configure its URL and shared HMAC secret before deployment.

Python Worker startup is heavier than a small JavaScript Worker. Monitor cold
starts and startup time after dependency changes.

## Troubleshooting

### `ModuleNotFoundError: No module named 'auth_thavarshan_com'`

Run:

```bash
uv run pywrangler sync
```

Confirm `wrangler.jsonc` points to `src/auth_thavarshan_com/main.py`. The
entrypoint registers a package alias because Wrangler bundles sibling Python
files as flat top-level modules.

### Local D1 table missing

Apply the local migration:

```bash
uv run pywrangler d1 migrations apply auth-thavarshan-com --local
```

### Email is not sent locally

This is expected. Development mode logs the verification URL and returns
`email_verification_sent: false`.

### `503 email_delivery_failed`

Production is missing Resend configuration, or Resend rejected the request.
Set `RESEND_API_KEY` and `EMAIL_FROM`, confirm the sender domain is verified,
and check Cloudflare logs.

### `JWT_PRIVATE_KEY` errors

Use a base64-encoded raw 32-byte Ed25519 seed or a PEM PKCS#8 Ed25519 private
key. RSA and ECDSA keys are rejected.

### `413 payload_too_large`

The request body exceeds 16 KiB. Send smaller JSON or move large data out of
the authentication request.

### Refresh returns `401` after a successful login

Refresh tokens are single-use. A concurrent or repeated refresh revokes the
session family. Serialize refresh calls and send the user to login after a
failed refresh.

### Browser CORS error

Set `CORS_ALLOW_ORIGINS` to the exact frontend origin, including scheme and
port. Restart or redeploy after changing configuration.

### `pywrangler` cannot find Wrangler

Install Node.js and npm, then retry. `pywrangler` invokes Wrangler through
`npx`.
