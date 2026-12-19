# auth.thavarshan.com

Private authentication and identity service for `auth.thavarshan.com`.

The service runs FastAPI on a Python 3.13 Cloudflare Worker. It stores data in
Cloudflare D1 and signs JWTs with Ed25519. It hashes passwords with Argon2id.
The service also supports rotating refresh tokens, Resend email verification,
invitation-based onboarding, self-service profiles, and administrator roles.

## Documentation

- [Usage Guide](docs/usage.md): setup, configuration, client integration,
  deployment, operations, and troubleshooting.
- [API Reference](docs/api.md): endpoint contracts, data models, validation
  rules, tokens, and error codes.

## Stack

- Python 3.13
- FastAPI
- Cloudflare Python Workers (`workers-py`, `pywrangler`)
- Cloudflare D1
- PyJWT with EdDSA / Ed25519
- Argon2id (`argon2-cffi`)
- Resend HTTP API for email
- `uv` for dependency management
- `pytest`, Ruff, and Pyright for quality checks

There is no ORM, Redis, queue, or Docker. Services depend on repository and
email protocols, and D1 access uses parameterized prepared statements.

## Requirements

- Python 3.13+
- [uv](https://docs.astral.sh/uv/)
- Node.js and npm (required by `pywrangler`, which invokes Wrangler)
- A Cloudflare account with a Workers and D1 subscription/plan
- A Resend account and verified sender for production email

## Project layout

```text
.
├── .env.example
├── .github/workflows/ci.yml
├── docs/
│   ├── api.md
│   └── usage.md
├── Makefile
├── migrations/
│   ├── 0001_initial.sql
│   ├── 0002_admin.sql
│   ├── 0003_username.sql
│   ├── 0004_webhooks.sql
│   ├── 0005_rate_limits.sql
│   ├── 0006_token_version.sql
│   ├── 0007_email_changes.sql
│   ├── 0008_invitations.sql
│   ├── 0009_roles.sql
│   └── 0010_maintenance_indexes.sql
├── pyproject.toml
├── scripts/
│   └── seed_admin.py
├── src/
│   └── auth_thavarshan_com/
│       ├── api/
│       │   ├── app.py
│       │   ├── dependencies.py
│       │   ├── errors.py
│       │   ├── kernel.py
│       │   ├── middleware.py
│       │   ├── providers.py
│       │   ├── resources.py
│       │   └── routes/
│       ├── contracts/
│       │   ├── errors/
│       │   ├── models/
│       │   ├── protocols/
│       │   └── values/
│       ├── core/
│       ├── db/
│       ├── repositories/
│       ├── security/
│       │   └── tokens/
│       ├── services/
│       ├── __init__.py
│       └── main.py
├── tests/
├── uv.lock
└── wrangler.jsonc
```

`src/auth_thavarshan_com/main.py` is the Worker entrypoint. It also starts the
ASGI application. Wrangler bundles sibling Python files as flat modules. The
entrypoint registers a package alias before it imports the app. This supports
package imports in both Workers and CPython.

`api/kernel.py` bootstraps the application and adds request IDs and structured
access logging. `api/providers.py` composes repositories and services through
FastAPI dependencies, while `api/resources.py` reads the request's Worker
bindings. Routes are grouped by feature, and `api/errors.py` centralizes the
public error responses.

## Local setup

1. Install dependencies:

   ```bash
   uv sync --all-groups
   ```

2. Create local environment variables:

   ```bash
   cp .env.example .env
   ```

3. Generate an Ed25519 private key and place the base64 value in
   `JWT_PRIVATE_KEY`:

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

4. Vendor Worker dependencies and start local development:

   ```bash
   uv run pywrangler sync
   uv run pywrangler d1 migrations apply auth-thavarshan-com --local
   make dev
   ```

   `make dev` shows output in the terminal and appends it to
   `logs/worker-dev-YYYY-MM-DD.log`. The `logs/` directory is Git-ignored, and
   newly created log files use owner-only permissions. Development logs can
   contain verification and invitation URLs; do not share them.

5. Verify the local Worker:

   ```bash
   curl http://127.0.0.1:8787/health
   ```

   Expected response:

   ```json
   {"status":"ok"}
   ```

`pywrangler sync` creates generated `python_modules/`, `.venv-workers/`, and
`pylock.toml` artifacts. They are ignored by Git.

## Environment variables

Wrangler loads `.env` automatically during local development. Production
values must be set as Worker secrets with `pywrangler secret put`.

| Variable | Required | Description |
| --- | --- | --- |
| `ENVIRONMENT` | Yes | `development` or `production`. Development logs verification and invitation URLs instead of sending email. |
| `AUTH_ISSUER` | Yes | JWT issuer. Use `https://auth.thavarshan.com` in production. |
| `AUTH_AUDIENCE` | Yes | JWT audience. Use `auth.thavarshan.com` in production. |
| `CORS_ALLOW_ORIGINS` | No | Comma-separated allowed origins. Empty by default. |
| `JWT_PRIVATE_KEY` | Yes | Base64 raw 32-byte Ed25519 seed or PEM PKCS#8 private key. |
| `JWT_ACTIVE_KID` | No | Key ID used for new JWTs. Derived from the public key when omitted. |
| `JWT_ADDITIONAL_PUBLIC_KEYS` | No | JSON object mapping key IDs to base64 raw Ed25519 public keys or PEM public keys, for key rotation. |
| `RESEND_API_KEY` | Production | Resend API key. |
| `EMAIL_FROM` | Production | Verified sender address. |
| `EMAIL_VERIFICATION_URL` | No | Frontend route that consumes the verification token. Set this explicitly; the API does not serve a verification page. Defaults to `https://auth.thavarshan.com/verify-email`. |
| `EMAIL_CHANGE_VERIFICATION_URL` | No | Frontend route for confirming a requested email change. Defaults to `https://auth.thavarshan.com/change-email`. |
| `INVITATION_SETUP_URL` | No | Frontend route for invitation password setup. Defaults to `https://auth.thavarshan.com/setup-password`. |
| `WEBHOOK_URLS` | No | Comma-separated lifecycle webhook endpoint URLs. Empty disables webhook delivery. |
| `RATE_LIMIT_WINDOW_SECONDS` | No | Fixed rate-limit window for all routes. Default `60`. |
| `RATE_LIMIT_LOGIN_IP_MAX` / `RATE_LIMIT_LOGIN_EMAIL_MAX` | No | Login attempts per window per IP / per email. Defaults `10` / `5`. |
| `RATE_LIMIT_REGISTER_IP_MAX` / `RATE_LIMIT_REGISTER_EMAIL_MAX` | No | Registration attempts per window per IP / per email. Defaults `5` / `5`. |
| `RATE_LIMIT_REFRESH_IP_MAX` | No | Refresh attempts per window per IP. Default `30`. |
| `RATE_LIMIT_VERIFY_IP_MAX` | No | Email-verification attempts per window per IP. Default `10`. |
| `RATE_LIMIT_INVITATION_IP_MAX` | No | Invitation create, resend, and password setup attempts per window per IP. Default `10`. |
| `RATE_LIMIT_INTROSPECT_IP_MAX` | No | Introspection calls per window per IP. Default `60`. |
| `RATE_LIMIT_LOGIN_LOCKOUT_THRESHOLD` / `RATE_LIMIT_LOGIN_LOCKOUT_WINDOW_SECONDS` | No | Consecutive login failures triggering lockout / lockout window. Defaults `10` / `900`. |

In development, verification and invitation setup URLs are logged and the
corresponding `email_*_sent` response fields are `false`. Never use development
mode in production. In production, missing Resend configuration fails closed
with an email delivery error.

### Key rotation

1. Generate a new Ed25519 key pair.
2. Add the old public key to `JWT_ADDITIONAL_PUBLIC_KEYS` under its old `kid`.
3. Set `JWT_PRIVATE_KEY` to the new private key.
4. Set `JWT_ACTIVE_KID` to the new key ID.
5. Deploy.
6. Wait for the maximum access-token lifetime (15 minutes) before removing the
   old public key.

`JWT_ADDITIONAL_PUBLIC_KEYS` format:

```json
{
  "old-key-id": "base64-raw-ed25519-public-key",
  "another-key-id": "-----BEGIN PUBLIC KEY-----\n...\n-----END PUBLIC KEY-----"
}
```

## D1 setup

The database name is `auth-thavarshan-com` and the binding is `DB`.

1. Create the database:

   ```bash
   uv run pywrangler d1 create auth-thavarshan-com
   ```

2. Replace the placeholder `database_id` in `wrangler.jsonc` with the real D1
   database ID.

3. Apply migrations locally:

   ```bash
   uv run pywrangler d1 migrations apply auth-thavarshan-com --local
   ```

4. Apply migrations remotely after configuring Cloudflare credentials:

   ```bash
   uv run pywrangler d1 migrations apply auth-thavarshan-com --remote
   ```

Do not apply remote migrations until the target database is confirmed.

### Schema

- `users`: UUID primary key, names, optional username, email, phone, password
  hash, date of birth, account flags, token version, and timestamps.
  Registration generates usernames. Migration `0003_username.sql` backfills
  them. A trigger bumps `token_version` when an account becomes inactive.
- `sessions`: refresh-token session family, SHA-256 token hash, expiry,
  revocation, replacement session, user foreign key.
- `email_verification_tokens`: single-use SHA-256 token hash, expiry, used
  timestamp, user foreign key.
- `email_change_requests`: one pending email change per user, with a hashed
  single-use token and expiry; deleting the user cascades the request.
- `webhook_deliveries`: outbound webhook outbox — event id/type, endpoint
  URL, JSON payload, delivery status (`pending`/`delivered`/`dead`),
  attempts, next-attempt time, and last error.
- `rate_limit_counters`: fixed-window counters keyed by route, dimension,
  and hashed IP/email (one row per key).
- `users.roles`: JSON array of consumer-defined role names, included as a
  snapshot in newly issued access tokens.

Foreign keys are enabled and cascading deletes are used for user-owned rows.
Admin accounts are protected by triggers from deletion, deactivation, and
demotion.

## API

See the [API Reference](docs/api.md) for full request/response schemas, error
codes, and validation rules.

Administrator endpoints require a bearer token belonging to a user with
`is_admin` enabled. Use `scripts/seed_admin.py` to bootstrap the first
administrator. Admins can promote users and assign consumer-defined roles, but
permanent administrator accounts cannot be demoted, deactivated, or deleted.
The user list uses ascending-ID cursor pagination and supports exact-email
filtering.

All responses use JSON. Errors use:

```json
{
  "error": {
    "code": "error_code",
    "message": "Human-readable message"
  }
}
```

Validation errors may include a `fields` object.

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | None | Liveness check (no dependency queries). |
| `GET` | `/ready` | None | Readiness check: D1 query plus production email configuration. |
| `POST` | `/v1/register` | None | Create a user and send verification email. |
| `POST` | `/v1/invitations` | Admin bearer token | Invite a user to set up a password. |
| `POST` | `/v1/invitations/{id}/resend` | Admin bearer token | Replace and resend an invitation link. |
| `POST` | `/v1/password/setup` | None | Set a password from an invitation link. |
| `POST` | `/v1/verify-email` | None | Consume a verification token. |
| `POST` | `/v1/login` | None | Authenticate and issue tokens. |
| `POST` | `/v1/refresh` | Refresh token | Rotate a refresh token and issue tokens. |
| `POST` | `/v1/logout` | Refresh token | Revoke one session. |
| `POST` | `/v1/logout-all` | Bearer access token | Revoke all sessions and access tokens for the user. |
| `POST` | `/v1/introspect` | None | Definitive access-token validity/revocation check. |
| `GET` | `/v1/me` | Bearer access token | Return the current user profile. |
| `PATCH` | `/v1/me` | Bearer access token | Update the current user profile. |
| `POST` | `/v1/me/email` | Bearer access token | Request a password-confirmed email change. |
| `POST` | `/v1/me/email/confirm` | Email token in body | Confirm the new email address. |
| `POST` | `/v1/me/password` | Bearer access token | Change password and revoke all tokens. |
| `PUT` | `/v1/users/{user_id}/roles` | Admin bearer token | Replace a user's assigned roles. |
| `GET` | `/v1/users` | Admin bearer token | List users with cursor pagination; optionally filter by exact email. |
| `GET` | `/v1/users/{user_id}` | Admin bearer token | Read any user's public profile, including inactive users. |
| `PATCH` | `/v1/users/{user_id}` | Admin bearer token | Update profile or activation state, or promote a user to admin. |
| `DELETE` | `/v1/users/{user_id}` | Admin bearer token | Permanently delete a user; permanent admins are protected. |
| `DELETE` | `/v1/me` | Bearer access token | Permanently delete the current user account. |
| `GET` | `/.well-known/jwks.json` | None | Public JWKS for token verification. |

### Registration

```bash
curl -X POST http://127.0.0.1:8787/v1/register \
  -H 'Content-Type: application/json' \
  -d '{
    "first_name": "Ada",
    "last_name": "Lovelace",
    "email": "ada@example.com",
    "phone": "+14155552671",
    "password": "Str0ng-Passw0rd!2026",
    "date_of_birth": "1990-01-02"
  }'
```

Email is normalized to lowercase. Phone numbers are normalized to `+digits`.
Date of birth is optional, must not be in the future, and must be in 1900 or
later. Passwords must be 12–128 characters and contain at least three of:
lowercase, uppercase, digit, symbol. Common passwords are rejected.

If email delivery fails in production, the created user is rolled back.
The service stores phone numbers but does not verify them. SMS verification is
out of scope for v1, so `phone_verified_at` remains `null`. Registration
generates a unique username from the user's name, such as `ada-lovelace`.
It adds numeric suffixes when names collide. Profiles include the username.
JWT claims do not include it.

### Login

```bash
curl -X POST http://127.0.0.1:8787/v1/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"ada@example.com","password":"Str0ng-Passw0rd!2026"}'
```

Unverified accounts receive `403` with `email_not_verified`. Invalid
credentials receive a generic `401` response. Inactive accounts receive `403`.

### Authenticated request

```bash
curl http://127.0.0.1:8787/v1/me \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

### Update profile

```bash
curl -X PATCH http://127.0.0.1:8787/v1/me \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "first_name": "Ada Augusta",
    "last_name": "King",
    "username": "ada-countess",
    "phone": "+14155559999",
    "date_of_birth": "1991-02-03"
  }'
```

Only `first_name`, `last_name`, `username`, `phone`, and `date_of_birth` are
mutable. Send `"date_of_birth": null` to clear it. This endpoint does not
change email, password, active status, or admin status. A username must have
3–30 lowercase letters, digits, or single interior hyphens. It must not be
reserved. It must be unique; otherwise, the API returns `409 username_in_use`.

### Delete account

```bash
curl -X DELETE http://127.0.0.1:8787/v1/me \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Deletion is permanent and cascades to sessions and verification tokens.
Permanent admin accounts return `403 admin_protected` and cannot be deleted.

### Refresh

```bash
curl -X POST http://127.0.0.1:8787/v1/refresh \
  -H 'Content-Type: application/json' \
  -d "{\"refresh_token\":\"$REFRESH_TOKEN\"}"
```

Refresh tokens are single-use. Rotation is atomic. Reuse or a concurrent
refresh race revokes the entire session family. After a family is revoked, all
refresh tokens in that family are rejected. Deactivated users cannot rotate
refresh tokens.

### Logout

```bash
curl -X POST http://127.0.0.1:8787/v1/logout \
  -H 'Content-Type: application/json' \
  -d "{\"refresh_token\":\"$REFRESH_TOKEN\"}"
```

### Logout all sessions

```bash
curl -X POST http://127.0.0.1:8787/v1/logout-all \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

## Tokens

- Access token: JWT, EdDSA/Ed25519, 15 minutes.
- Refresh token: opaque `secrets.token_urlsafe(48)`, 30 days, stored as SHA-256.
- Email verification token: opaque `secrets.token_urlsafe(32)`, 24 hours,
  stored as SHA-256.
- Email-change token: opaque `secrets.token_urlsafe(32)`, 24 hours,
  stored as SHA-256.
- JWT claims: `sub`, `iss`, `aud`, `iat`, `exp`, `jti`, `ver` (token
  version), and `roles` (the role snapshot at issuance).
- JWT header includes `kid`.
- JWKS is public and cached for 5 minutes.
- Access tokens contain no email, phone, name, username, or date of birth.
- Logout-all, password changes, and deactivation bump the user's token
  version. The service checks it on each request. This invalidates access
  tokens on their next check. Consumers that verify signatures locally still
  work. Call `POST /v1/introspect` to confirm revocation. Single logout
  revokes only its refresh session.
- Admin role changes also bump `token_version`; consumers verifying JWTs
  offline should introspect tokens when they need immediate role revocation.

## Observability

`GET /health` is a liveness probe. It does not check dependencies.
`GET /ready` runs a D1 query and checks email configuration in production.
It returns `503` with per-check status if a dependency fails. Uptime monitors
can use it to detect outages.

The service sends lifecycle events to the comma-separated `WEBHOOK_URLS`
endpoints. Event types include `user.created`, `user.verified`, `user.updated`,
`user.deleted`, and `session.revoked`. It signs each webhook with Ed25519.
The D1 outbox stores deliveries until the scheduled handler sends them.
The handler retries with exponential backoff and marks deliveries dead after
eight attempts. Consumers verify signatures with JWKS public keys. They
deduplicate events by payload `id`. Welcome, profile update, and account
deletion emails run best-effort alongside verification emails.

The every-minute cron trigger (`* * * * *`) is disabled in `wrangler.jsonc`.
Python Worker scheduled invocations used 26 ms CPU. Workers Free allows 10 ms.
The handler and dispatch code remain intact. D1 keeps queued outbox rows with
`status = 'pending'`. To enable per-minute delivery, add `"* * * * *"` to
`triggers.crons` in `wrangler.jsonc`.

A daily cron runs bounded D1 cleanup at 03:00 UTC. It removes expired sessions
after a seven-day replay-detection grace period. It removes expired verification
and email-change records after seven days. It removes accepted invitations
after 30 days and dead webhooks after 90 days. It also removes stale rate-limit
windows. Pending invitations remain available for resend. The service retains
delivered webhooks for 14 days. Each run removes at most 500 rows per table.

Security events use structured logs. Workers Logs and Logpush can query these
events. Names include `auth.login_succeeded`, `auth.login_failed`,
`auth.refresh_reuse_detected`, `email.delivery_failed`, and
`readiness.check_failed`. The `http.request` access logs also include request
IDs. Production logs never include passwords, tokens, or verification URLs.
See the [API Reference](docs/api.md#observability) for all event names.

## Security notes

- Password hashing uses Argon2id with `time_cost=2`, `memory_cost=19456`,
  `parallelism=1`, `hash_len=32`, and `salt_len=16`.
- Login performs a dummy Argon2 verification for unknown accounts to reduce
  timing differences.
- JWT verification restricts algorithms to EdDSA and validates issuer,
  audience, expiry, and issued-at time.
- Responses include HSTS, CSP, referrer policy, content-type sniffing
  protection, and frame denial headers.
- Request bodies are limited to 16 KiB.
- FastAPI docs, Redoc, and OpenAPI are disabled.
- CORS is deny-by-default unless `CORS_ALLOW_ORIGINS` is configured.
- Secrets must be stored as Worker secrets, not in `wrangler.jsonc` or source.

### Cloudflare free-plan CPU limitation

Local Argon2id hashing takes about 29 ms. Verification takes about 19 ms.
Workers Free allows 10 ms CPU per invocation. Production password hashing
will likely exceed this limit. Treat this as a deployment blocker for
production authentication on the free plan.

Recommended options:

1. Use the Workers Paid plan and measure actual Worker CPU usage.
2. Move password hashing to a dedicated service if the paid plan is not
   acceptable.

Do not silently weaken Argon2id parameters to fit the free plan without a
security review.

The current deployment completed Argon2id hashing before it found missing
email configuration. Its CPU allocation was sufficient for that request.
This does not prove that Workers Free can support the service.

### Rate limiting

Fixed-window limits are enforced in the application using D1 counters
with atomic upserts, shared across workers. `POST /v1/login`,
`POST /v1/register`, `POST /v1/refresh`, and `POST /v1/verify-email`
are limited per `CF-Connecting-IP` (client-supplied forwarding headers
are ignored) and, where an email is available, per normalized email.
Every attempt counts; exceeding a limit returns `429 rate_limited`
with `Retry-After`. Repeated login failures lock the account for
15 minutes by default (10 failures), cleared by a successful login.
Limits are configurable via `RATE_LIMIT_*` environment variables.
Cloudflare WAF rules can still be layered on top as an outer defense.

### CORS

Set exact origins:

```text
CORS_ALLOW_ORIGINS=https://app.thavarshan.com,https://admin.thavarshan.com
```

Do not use `*` for production browser clients.

## Testing

Run all checks:

```bash
make check
```

Or individually:

```bash
uv run ruff check .
uv run ruff format --check .
uv run python -m compileall -q src tests
uv run interrogate src
uv run pyright
uv run pytest
```

Current local results:

- `239 passed`
- Coverage `91.83%` with a required minimum of `90%`
- Ruff checks pass
- Ruff format check passes
- Python syntax and source docstring coverage checks pass
- Pyright reports `0 errors`

Tests use real SQLite through a local D1 adapter rather than database mocks.
Email delivery is monkeypatched by default; email boundary tests use the real
implementation path.

The Worker runtime is smoke-tested separately with `pywrangler dev`. A local
smoke test has verified `GET /health` and the registration, verification,
login, `/me`, JWKS, and refresh flows against the local D1 database.

## CI and deployments

`.github/workflows/ci.yml` runs on pushes and pull requests to `main`:

- `uv sync --locked --all-groups`
- Ruff lint
- Ruff format check
- Python syntax and source docstring coverage
- Vale prose checks
- Pyright
- Pytest with coverage
- A Worker smoke test that runs `pywrangler sync` and checks `GET /health`

The workflow then runs a `ci-gate` job that succeeds only when both jobs pass.
On pushes to `main`, a `deploy-check` job verifies the Cloudflare API token
before the `deploy` job runs. You can also run the workflow manually from the
Actions tab with the `main` branch selected. Pull requests never deploy.

The deploy job targets the `production` GitHub Environment, applies remote D1
migrations, deploys with `pywrangler deploy`, verifies `/health`, and records a
GitHub deployment. Add this repository secret:

- `CLOUDFLARE_API_TOKEN` with Workers Scripts:Edit, D1:Edit, Workers Routes:Edit, Zone:Read, and DNS:Edit permissions for `thavarshan.com`.

Set this `production` environment variable:

- `CLOUDFLARE_ACCOUNT_ID`: the Cloudflare account ID. This is an identifier,
  not a secret.

If `CLOUDFLARE_API_TOKEN` is missing, deployment is skipped with a warning and
CI still passes. Configure required reviewers on the `production` environment
if deployments should require approval.

## Deployment

1. Create the D1 database and set the real `database_id` in `wrangler.jsonc`.
2. Apply remote migrations.
3. Set Worker secrets:

   ```bash
   uv run pywrangler secret put JWT_PRIVATE_KEY
   uv run pywrangler secret put RESEND_API_KEY
   uv run pywrangler secret put EMAIL_FROM
   ```

   Set `JWT_ACTIVE_KID` and `JWT_ADDITIONAL_PUBLIC_KEYS` through the dashboard
   or `pywrangler secret put` when rotating keys.

4. Confirm the custom domain route and Cloudflare zone.
5. Deploy:

   ```bash
   uv run pywrangler deploy
   ```

6. Verify:

   ```bash
   curl https://auth.thavarshan.com/health
   ```

The CI workflow also deploys to production on `main` after all checks pass and
the Cloudflare secrets are present. Both paths use the same
`pywrangler deploy` command.

Do not deploy with the placeholder D1 ID, missing JWT key, or missing
production email configuration.

## Admin seeding

`scripts/seed_admin.py` creates or updates a permanent admin account. It reads
credentials from environment variables, hashes the password with Argon2id, and
applies an upsert to D1. Never commit admin credentials.

```bash
export ADMIN_EMAIL="admin@example.com"
export ADMIN_PASSWORD="use-a-strong-password"
export ADMIN_FIRST_NAME="Admin"
export ADMIN_LAST_NAME="User"
export ADMIN_PHONE="+15555550123"

uv run python scripts/seed_admin.py --remote
```

The seeded account is active, email-verified, and protected from deletion,
deactivation, and demotion by database triggers. Running the script again
updates the password and profile without creating a duplicate account.

The script checks the password against the registration policy. It prints a
warning if the password is weak. It still creates the account so you can manage
existing credentials deliberately.

## Free-plan considerations

Verify current Cloudflare limits before relying on the free plan. The main
known risks are:

- Argon2id CPU usage versus the Workers free-plan 10 ms CPU limit.
- D1 daily read/write quotas under authentication traffic.
- WAF rate-limiting availability and rule limits on the selected plan.
- Custom domain and DNS requirements.

The current `pywrangler deploy --dry-run` bundle is about 18,627 KiB
uncompressed, below Cloudflare's current 64 MiB uncompressed Worker limit.
Bundle size is not the blocking issue; CPU time is.

For production authentication, the Workers Paid plan is the recommended
starting point.

## Troubleshooting

### `ModuleNotFoundError: No module named 'auth_thavarshan_com'`

Run `uv run pywrangler sync` and confirm `wrangler.jsonc` points to
`src/auth_thavarshan_com/main.py`. The entrypoint registers the package alias
required by Wrangler's flat module bundling.

### Local D1 table missing

Apply migrations:

```bash
uv run pywrangler d1 migrations apply auth-thavarshan-com --local
```

### Email not sent in development

This is expected. Development mode logs the verification URL and returns
`email_verification_sent: false`. Configure `RESEND_API_KEY` and `EMAIL_FROM`
for production delivery.

### `JWT_PRIVATE_KEY` errors

Use either a base64-encoded raw 32-byte Ed25519 seed or a PEM PKCS#8 private
key. The key must be an Ed25519 key, not RSA or ECDSA.

## License

MIT. See `LICENSE`.
