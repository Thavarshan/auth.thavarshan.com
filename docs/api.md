# API Reference

Base URL:

- Production: `https://auth.thavarshan.com`
- Local: `http://127.0.0.1:8787`

All endpoints are versioned under `/v1` except `/health` and
`/.well-known/jwks.json`.

This service does not expose OpenAPI, Swagger UI, or Redoc. This document and
the [Usage Guide](usage.md) are the API contract.

## Contents

- [Conventions](#conventions)
- [Authentication](#authentication)
- [Errors](#errors)
- [Endpoint summary](#endpoint-summary)
- [Health](#health)
- [Readiness](#readiness)
- [Register](#register)
- [Invitations](#invitations)
- [Set up invited password](#set-up-invited-password)
- [Verify email](#verify-email)
- [Login](#login)
- [Refresh](#refresh)
- [Logout](#logout)
- [Logout all sessions](#logout-all-sessions)
- [Introspect token](#introspect-token)
- [Token revocation](#token-revocation)
- [Current user](#current-user)
- [Update current user](#update-current-user)
- [Assign user roles](#assign-user-roles)
- [Admin user management](#admin-user-management)
- [Change email address](#change-email-address)
- [Change password](#change-password)
- [Delete current user](#delete-current-user)
- [JWKS](#jwks)
- [Data models](#data-models)
- [Validation rules](#validation-rules)
- [Tokens](#tokens)
- [Observability](#observability)
- [Webhooks](#webhooks)
- [Security headers](#security-headers)
- [CORS](#cors)
- [Rate limiting](#rate-limiting)
- [Versioning](#versioning)
- [Out of scope](#out-of-scope)

## Conventions

### Request format

- Send JSON bodies with `Content-Type: application/json`.
- Request bodies are limited to 16 KiB. Larger bodies return
  `413 payload_too_large`.
- Unknown request fields are rejected with `422 validation_error`.
- There are no cookies. Tokens are sent in JSON bodies or the
  `Authorization` header.

### Response format

- Successful responses are JSON except `204 No Content` responses.
- Timestamps are UTC ISO 8601 strings with second precision and a `Z` suffix,
  for example `2026-12-06T01:37:04Z`.
- IDs are UUID strings.
- `is_active` and `is_admin` are booleans.
- `null` is used for absent optional values.

### Authentication header

Protected endpoints use:

```http
Authorization: Bearer <access_token>
```

The scheme is case-insensitive. A missing or empty token returns
`401 missing_token`. An invalid, expired, or incorrectly signed token returns
`401 invalid_token`.

## Authentication

The service issues two tokens on login and refresh:

- A short-lived JWT access token, valid for 15 minutes.
- A single-use opaque refresh token, valid for 30 days.

Use the access token for authenticated API calls. Use the refresh token only
to obtain a new token pair at `POST /v1/refresh`.

Access tokens are stateless. The service verifies them locally with the active
Ed25519 public key and does not query D1 for every request. Logout revokes
refresh sessions; it does not revoke an already-issued access token.

## Errors

All errors use this shape:

```json
{
  "error": {
    "code": "invalid_credentials",
    "message": "Invalid email or password"
  }
}
```

Validation errors include a `fields` array:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "fields": [
      {
        "field": "email",
        "message": "value is not a valid email address"
      }
    ]
  }
}
```

### Error codes

| Code                           | HTTP status | Meaning                                                                             |
| ------------------------------ | ----------- | ----------------------------------------------------------------------------------- |
| `validation_error`             | `422`       | Request body, query, or path validation failed.                                     |
| `payload_too_large`            | `413`       | Request body exceeds 16 KiB.                                                        |
| `email_in_use`                 | `409`       | An account with this email already exists.                                          |
| `email_unchanged`              | `409`       | The requested email is already the account's current email.                         |
| `username_in_use`              | `409`       | The requested username is already taken by another account.                         |
| `rate_limited`                 | `429`       | Too many attempts for this IP/email; see `Retry-After`.                             |
| `email_delivery_failed`        | `503`       | Verification or invitation email could not be sent.                                 |
| `invitation_not_found`         | `404`       | The invitation does not exist.                                                      |
| `invitation_already_accepted`  | `409`       | An accepted invitation cannot be resent.                                            |
| `invalid_password_setup_token` | `400`       | Setup token is invalid, expired, or already used.                                   |
| `admin_required`               | `403`       | The authenticated account is not an administrator.                                  |
| `user_not_found`               | `404`       | The requested user does not exist.                                                  |
| `invalid_verification_token`   | `400`       | Verification token is invalid, expired, or already used.                            |
| `invalid_email_change_token`   | `400`       | Email-change token is invalid, expired, or already used.                            |
| `invalid_credentials`          | `401`       | Email or password is incorrect.                                                     |
| `email_not_verified`           | `403`       | The account exists but the email is not verified.                                   |
| `account_inactive`             | `403`       | The account is deactivated.                                                         |
| `admin_protected`              | `403`       | Permanent admin accounts cannot be deleted, deactivated, or demoted.                |
| `invalid_refresh_token`        | `401`       | Refresh token is invalid, expired, revoked, reused, or belongs to an inactive user. |
| `missing_token`                | `401`       | The `Authorization` header is missing or empty.                                     |
| `invalid_token`                | `401`       | The access token is invalid or expired.                                             |
| `internal_error`               | `500`       | Unexpected server error. Internals are not exposed.                                 |

### Status codes

| Status                      | Usage                                                     |
| --------------------------- | --------------------------------------------------------- |
| `200 OK`                    | Successful read or token operation.                       |
| `201 Created`               | Registration succeeded.                                   |
| `202 Accepted`              | An invitation or email-change request was accepted.       |
| `204 No Content`            | Logout, password change, or account deletion succeeded.    |
| `400 Bad Request`           | Invalid verification token.                               |
| `401 Unauthorized`          | Authentication or refresh failure.                        |
| `403 Forbidden`             | Email not verified, account inactive, or admin protected. |
| `404 Not Found`             | A requested user or invitation does not exist.             |
| `409 Conflict`              | Duplicate email or username.                              |
| `413 Payload Too Large`     | Body exceeds the limit.                                   |
| `422 Unprocessable Entity`  | Validation failure.                                       |
| `429 Too Many Requests`     | Rate limit or login lockout; see `Retry-After`.           |
| `500 Internal Server Error` | Unexpected failure.                                       |
| `503 Service Unavailable`   | Email delivery is unavailable or misconfigured.           |

## Endpoint summary

| Method     | Path                       | Authentication        | Success |
| ---------- | -------------------------- | --------------------- | ------- |
| `GET`    | `/health`                | None                  | `200` |
| `GET`    | `/ready`                 | None                  | `200` or `503` |
| `POST`   | `/v1/register`      | None                  | `201` |
| `POST`   | `/v1/invitations`   | Admin bearer token    | `202` |
| `POST`   | `/v1/invitations/{id}/resend` | Admin bearer token | `202` |
| `POST`   | `/v1/password/setup` | None                 | `200` |
| `POST`   | `/v1/verify-email`  | None                  | `200` |
| `POST`   | `/v1/login`         | None                  | `200` |
| `POST`   | `/v1/refresh`       | Refresh token in body | `200` |
| `POST`   | `/v1/logout`        | Refresh token in body | `204` |
| `POST`   | `/v1/logout-all`    | Bearer access token   | `204` |
| `POST`   | `/v1/introspect`    | None                  | `200` |
| `GET`    | `/v1/me`            | Bearer access token   | `200` |
| `PATCH`  | `/v1/me`            | Bearer access token   | `200` |
| `POST`   | `/v1/me/email`      | Bearer access token   | `202` |
| `POST`   | `/v1/me/email/confirm` | Email token in body | `200` |
| `POST`   | `/v1/me/password`   | Bearer access token   | `204` |
| `PUT`    | `/v1/users/{user_id}/roles` | Admin bearer token | `200` |
| `DELETE` | `/v1/me`            | Bearer access token   | `204` |
| `GET`    | `/v1/users`         | Admin bearer token    | `200` |
| `GET`    | `/v1/users/{user_id}` | Admin bearer token   | `200` |
| `PATCH`  | `/v1/users/{user_id}` | Admin bearer token   | `200` |
| `DELETE` | `/v1/users/{user_id}` | Admin bearer token   | `204` |
| `GET`    | `/.well-known/jwks.json` | None                  | `200` |

## Health

### `GET /health`

Liveness check. Does not query D1.

**Authentication:** none.

**Request body:** none.

**Success:** `200 OK`

```json
{
  "status": "ok"
}
```

**Errors:** none expected.

**Notes:**

- This endpoint is suitable for uptime checks.
- It does not prove that D1 or email delivery is configured. Use
  `/ready` for dependency checks.

## Readiness

### `GET /ready`

Check that the dependencies requests need are available.

**Authentication:** none.

**Request body:** none.

**Success:** `200 OK` when every check passes.

```json
{
  "status": "ready",
  "checks": {
    "database": "ok",
    "email": "ok"
  }
}
```

**Failure:** `503 Service Unavailable` when any check fails. The body
uses the same shape with `status: "not_ready"` and the failing check
marked `"error"`; it is not wrapped in the error envelope.

```json
{
  "status": "not_ready",
  "checks": {
    "database": "error",
    "email": "ok"
  }
}
```

**Checks:**

| Check      | Pass condition                                                                 |
| ---------- | ------------------------------------------------------------------------------ |
| `database` | A trivial `SELECT 1` query against D1 succeeds.                                |
| `email`    | In production (`ENVIRONMENT=production`), `RESEND_API_KEY` and `EMAIL_FROM` are configured. Outside production this check always passes. |

**Notes:**

- Point uptime monitors that should detect dependency outages at
  `/ready`; keep `/health` for pure liveness.
- Responses are not cached (`Cache-Control: no-store`).
- Check failures are logged as `readiness.check_failed` events; no
  configuration values are exposed in the response.

## Register

### `POST /v1/register`

Create an unverified user and send an email verification message.

**Authentication:** none.

**Request body:**

| Field             | Type           | Required | Rules                                                                                               |
| ----------------- | -------------- | -------- | --------------------------------------------------------------------------------------------------- |
| `first_name`    | string         | Yes      | 1–100 characters after whitespace normalization; no control characters.                            |
| `last_name`     | string         | Yes      | 1–100 characters after whitespace normalization; no control characters.                            |
| `email`         | string         | Yes      | Valid email address; stored lowercase; must be unique.                                              |
| `phone`         | string         | Yes      | 1–32 input characters; normalized to `+digits`; 8–15 digits; must not start with `0`.         |
| `password`      | string         | Yes      | 12–128 characters; at least 3 of lowercase, uppercase, digit, symbol; not a known common password. |
| `date_of_birth` | string or null | No       | `YYYY-MM-DD`; not in the future; year 1900 or later.                                              |

Unknown fields are rejected.

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/register \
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

**Success:** `201 Created`

```json
{
  "user": {
    "id": "2e4902a9-e68e-4035-ab6f-6de966a6d7b1",
    "first_name": "Ada",
    "last_name": "Lovelace",
    "username": "ada-lovelace",
    "email": "ada@example.com",
    "phone": "+14155552671",
    "date_of_birth": "1990-01-02",
    "is_active": true,
    "is_admin": false,
    "roles": [],
    "email_verified_at": null,
    "phone_verified_at": null,
    "last_login_at": null,
    "created_at": "2026-12-06T01:36:59Z",
    "updated_at": "2026-12-06T01:36:59Z"
  },
  "email_verification_sent": true
}
```

**Errors:**

| Status  | Code                      | Cause                                 |
| ------- | ------------------------- | ------------------------------------- |
| `409` | `email_in_use`          | Email already registered.             |
| `429` | `rate_limited`          | Registration attempt limit exceeded.  |
| `413` | `payload_too_large`     | Body exceeds 16 KiB.                  |
| `422` | `validation_error`      | Invalid or unknown fields.            |
| `503` | `email_delivery_failed` | Verification email could not be sent. |

**Notes:**

- Registration does not return tokens. The user must verify email and log in.
- In production, if email delivery fails, the created user is rolled back.
- In development, `email_verification_sent` is `false` and the verification URL
  is logged instead of sent.
- Phone numbers are stored but not verified. `phone_verified_at` remains
  `null`.
- A unique `username` is generated from the name (slug of first and last
  name, with a `-2`, `-3`, ... suffix on collision) and returned in the
  user profile. It is not accepted at registration; change it with
  `PATCH /v1/me`.
- There is no resend-verification endpoint in v1.

## Invitations

### `POST /v1/invitations`

Create an account on behalf of a user and email a one-time password setup link.
Only an authenticated administrator can issue an invitation. The invited user
starts with an unverified email and a random, unusable password.

**Authentication:** Bearer access token for an account with `is_admin: true`.

**Request body:**

| Field           | Type           | Required | Rules |
| --------------- | -------------- | -------- | ----- |
| `first_name`    | string         | Yes      | 1–100 characters after whitespace normalization. |
| `last_name`     | string         | Yes      | 1–100 characters after whitespace normalization. |
| `email`         | string         | Yes      | Valid, unique email; stored lowercase. |
| `phone`         | string         | Yes      | International number normalized to `+digits`; 8–15 digits. |
| `date_of_birth` | string or null | No       | `YYYY-MM-DD`; not in the future; year 1900 or later. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/invitations \
  -H "Authorization: Bearer $ADMIN_ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "first_name": "Grace",
    "last_name": "Hopper",
    "email": "grace@example.com",
    "phone": "+14155552672"
  }'
```

**Success:** `202 Accepted`

```json
{
  "id": "2e4902a9-e68e-4035-ab6f-6de966a6d7b1",
  "email": "grace@example.com",
  "email_sent": true
}
```

The invitation ID is used to resend the link. In development, email delivery is
skipped, `email_sent` is `false`, and the setup URL is logged.

**Errors:**

| Status | Code                   | Cause |
| ------ | ---------------------- | ----- |
| `401`  | `missing_token`        | Missing bearer access token. |
| `401`  | `invalid_token`        | Access token is invalid or expired. |
| `403`  | `admin_required`       | Caller is not an administrator. |
| `409`  | `email_in_use`         | An account already uses this email. |
| `409`  | `username_in_use`      | No generated username is available. |
| `422`  | `validation_error`     | Invalid invitation details. |
| `429`  | `rate_limited`         | Invitation rate limit exceeded. |
| `503`  | `email_delivery_failed`| Invitation email could not be sent; the account is rolled back. |

### `POST /v1/invitations/{id}/resend`

Send a fresh setup link for a pending invitation. Resending replaces the stored
token hash, so any earlier link immediately stops working. Resending is refused
after password setup has completed.

**Authentication:** Bearer access token for an account with `is_admin: true`.

**Success:** `202 Accepted`, with the same response shape as invitation
creation. In development the email is skipped, `email_sent` is `false`, and the
new setup URL is logged.

**Errors:**

| Status | Code                          | Cause |
| ------ | ----------------------------- | ----- |
| `403`  | `admin_required`              | Caller is not an administrator. |
| `404`  | `invitation_not_found`        | Invitation does not exist. |
| `409`  | `invitation_already_accepted` | Password setup has already completed. |
| `429`  | `rate_limited`                | Invitation rate limit exceeded. |
| `503`  | `email_delivery_failed`       | Invitation email could not be sent. |

Invitations expire after 72 hours. Only a SHA-256 hash of the opaque setup
token is stored.

## Set up invited password

### `POST /v1/password/setup`

Choose a password using a valid invitation link. Completing setup also verifies
the invited email address.

**Authentication:** none.

**Request body:**

| Field      | Type   | Required | Rules |
| ---------- | ------ | -------- | ----- |
| `token`    | string | Yes      | Opaque token from the invitation email. |
| `password` | string | Yes      | Same strength policy as registration. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/password/setup \
  -H 'Content-Type: application/json' \
  -d '{"token":"invitation-token-from-email","password":"Str0ng-Passw0rd!2026"}'
```

**Success:** `200 OK`

```json
{"message":"Password set and email verified"}
```

The link is single-use; expired, used, unknown, or replaced links return
`400 invalid_password_setup_token`. All setup attempts are rate limited.
After setup, the user can log in with the chosen password.

## Verify email

### `POST /v1/verify-email`

Consume a single-use email verification token.

**Authentication:** none.

**Request body:**

| Field     | Type   | Required | Rules               |
| --------- | ------ | -------- | ------------------- |
| `token` | string | Yes      | 16–512 characters. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/verify-email \
  -H 'Content-Type: application/json' \
  -d '{"token":"verification-token-from-email"}'
```

**Success:** `200 OK`

```json
{
  "message": "Email verified"
}
```

**Errors:**

| Status  | Code                           | Cause                                       |
| ------- | ------------------------------ | ------------------------------------------- |
| `400` | `invalid_verification_token` | Token is unknown, expired, or already used. |
| `429` | `rate_limited`          | Verification attempt limit exceeded.  |
| `413` | `payload_too_large`          | Body exceeds 16 KiB.                        |
| `422` | `validation_error`           | Missing or malformed token field.           |

**Notes:**

- Tokens expire after 24 hours.
- A successful verification marks every unused verification token for the user
  as used.
- Verification does not issue tokens or log the user in.

## Login

### `POST /v1/login`

Authenticate a verified, active user and create a new refresh session.

**Authentication:** none.

**Request body:**

| Field        | Type   | Required | Rules                                            |
| ------------ | ------ | -------- | ------------------------------------------------ |
| `email`    | string | Yes      | Valid email address. Lookup is case-insensitive. |
| `password` | string | Yes      | 1–256 characters.                               |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"ada@example.com","password":"Str0ng-Passw0rd!2026"}'
```

**Success:** `200 OK`

```json
{
  "access_token": "eyJhbGciOiJFZERTQSIsImtpZCI6Ii4uLiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "opaque-refresh-token",
  "token_type": "Bearer",
  "expires_in": 900
}
```

**Errors:**

| Status  | Code                    | Cause                           |
| ------- | ----------------------- | ------------------------------- |
| `401` | `invalid_credentials` | Email or password is incorrect. |
| `429` | `rate_limited`          | Login attempt limit or lockout.       |
| `403` | `email_not_verified`  | Email has not been verified.    |
| `403` | `account_inactive`    | Account is deactivated.         |
| `413` | `payload_too_large`   | Body exceeds 16 KiB.            |
| `422` | `validation_error`    | Invalid or unknown fields.      |

**Notes:**

- Invalid credentials are intentionally generic.
- Unknown accounts perform a dummy Argon2 verification to reduce timing
  differences.
- A successful login updates `last_login_at` and creates a new session family.
- `expires_in` is always `900` seconds.

## Refresh

### `POST /v1/refresh`

Rotate a refresh token and issue a new token pair.

**Authentication:** refresh token in the request body.

**Request body:**

| Field             | Type   | Required | Rules               |
| ----------------- | ------ | -------- | ------------------- |
| `refresh_token` | string | Yes      | 16–512 characters. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/refresh \
  -H 'Content-Type: application/json' \
  -d '{"refresh_token":"opaque-refresh-token"}'
```

**Success:** `200 OK`

```json
{
  "access_token": "eyJhbGciOiJFZERTQSIsImtpZCI6Ii4uLiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "new-opaque-refresh-token",
  "token_type": "Bearer",
  "expires_in": 900
}
```

**Errors:**

| Status  | Code                      | Cause                                                                       |
| ------- | ------------------------- | --------------------------------------------------------------------------- |
| `401` | `invalid_refresh_token` | Token is unknown, expired, revoked, reused, or belongs to an inactive user. |
| `429` | `rate_limited`          | Refresh attempt limit exceeded.       |
| `413` | `payload_too_large`     | Body exceeds 16 KiB.                                                        |
| `422` | `validation_error`      | Missing or malformed token field.                                           |

**Notes:**

- Refresh tokens are single-use.
- Rotation is atomic.
- Reuse or a concurrent refresh race revokes the entire session family.
- Clients must serialize refresh calls. Do not send concurrent refreshes with
  the same token.
- After a failed refresh, clear the session and require login.

## Logout

### `POST /v1/logout`

Revoke the session identified by a refresh token.

**Authentication:** refresh token in the request body.

**Request body:**

| Field             | Type   | Required | Rules               |
| ----------------- | ------ | -------- | ------------------- |
| `refresh_token` | string | Yes      | 16–512 characters. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/logout \
  -H 'Content-Type: application/json' \
  -d '{"refresh_token":"opaque-refresh-token"}'
```

**Success:** `204 No Content`

**Errors:**

| Status  | Code                  | Cause                             |
| ------- | --------------------- | --------------------------------- |
| `413` | `payload_too_large` | Body exceeds 16 KiB.              |
| `422` | `validation_error`  | Missing or malformed token field. |

**Notes:**

- Logout is idempotent.
- Well-formed unknown, expired, or already revoked tokens still return `204`.
- Only the session family identified by the token is affected.
- The access token issued alongside this session is not individually
  revoked; it remains usable until expiry or a version bump (see
  [Token revocation](#token-revocation)). Use logout-all to sign out
  everywhere.

## Logout all sessions

### `POST /v1/logout-all`

Revoke every active refresh session for the authenticated user.

**Authentication:** Bearer access token.

**Request body:** none.

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/logout-all \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

**Success:** `204 No Content`

**Errors:**

| Status  | Code                  | Cause                                      |
| ------- | --------------------- | ------------------------------------------ |
| `401` | `missing_token`     | Missing or empty `Authorization` header. |
| `401` | `invalid_token`     | Invalid or expired access token.           |
| `413` | `payload_too_large` | Body exceeds 16 KiB.                       |

**Notes:**

- Revokes every refresh session and bumps the user's token version,
  invalidating all outstanding access tokens immediately (see
  [Token revocation](#token-revocation)).
- This endpoint does not require a refresh token.

## Introspect token

### `POST /v1/introspect`

Report whether an access token is currently usable. This is the
definitive check for consumers that verify signatures locally but
need revocation state for high-risk actions.

**Authentication:** none (the token being checked is the credential);
rate limited per client IP (60/min by default).

**Request body:**

| Field   | Type   | Required | Rules              |
| ------- | ------ | -------- | ------------------ |
| `token` | string | Yes      | 16–2048 characters. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/introspect \
  -H 'Content-Type: application/json' \
  -d '{"token":"eyJhbGciOiJFZERTQSIs..."}'
```

**Success:** `200 OK` — always, including for invalid tokens.

```json
{
  "active": true,
  "sub": "2e4902a9-e68e-4035-ab6f-6de966a6d7b1",
  "username": "ada-lovelace",
  "ver": 1,
  "exp": 1796500000
}
```

`active` is `false` (identity fields `null`) for expired, badly
signed, revoked, or malformed tokens, and for tokens whose account no
longer exists or is deactivated. Signature and expiry are checked
statelessly first, so malformed tokens cost no database read.

**Errors:**

| Status  | Code                  | Cause                             |
| ------- | --------------------- | --------------------------------- |
| `413` | `payload_too_large` | Body exceeds 16 KiB.              |
| `422` | `validation_error`  | Missing or malformed token field. |
| `429` | `rate_limited`        | Introspection limit exceeded.     |

## Token revocation

Every access token carries a `ver` claim with the user's token
version at issuance. The version is bumped — invalidating all
outstanding access tokens at once — by:

- `POST /v1/logout-all`
- account deactivation (`is_active` set to `0`)
- password change (`POST /v1/me/password`)
- role assignment (`PUT /v1/users/{user_id}/roles`)

Account deletion removes the user, which is equivalent. Tokens
issued before versioning existed have no `ver` claim and read as
version 0.

Bound: this service checks the version against D1 on every
authenticated request, so revocation takes effect on the next
request. Consumers that only verify signatures locally keep working
unchanged, but their tokens stay usable until expiry unless they
also check revocation — call `POST /v1/introspect` for a definitive
answer, or track the `session.revoked` webhook (`scope: "all"`)
against the token's `ver` claim. Single-session logout does not bump
the version; use logout-all for global sign-out.

## Current user

### `GET /v1/me`

Return the authenticated user's public profile.

**Authentication:** Bearer access token.

**Request body:** none.

**Example request:**

```bash
curl https://auth.thavarshan.com/v1/me \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

**Success:** `200 OK`

```json
{
  "id": "2e4902a9-e68e-4035-ab6f-6de966a6d7b1",
  "first_name": "Ada",
  "last_name": "Lovelace",
  "username": "ada-lovelace",
  "email": "ada@example.com",
  "phone": "+14155552671",
  "date_of_birth": "1990-01-02",
  "is_active": true,
  "is_admin": false,
  "roles": [],
  "email_verified_at": "2026-12-06T01:37:04Z",
  "phone_verified_at": null,
  "last_login_at": "2026-12-06T01:37:04Z",
  "created_at": "2026-12-06T01:36:59Z",
  "updated_at": "2026-12-06T01:37:04Z"
}
```

**Errors:**

| Status  | Code                 | Cause                                                      |
| ------- | -------------------- | ---------------------------------------------------------- |
| `401` | `missing_token`    | Missing or empty `Authorization` header.                 |
| `401` | `invalid_token`    | Invalid or expired access token, or user no longer exists. |
| `403` | `account_inactive` | User is deactivated.                                       |

**Notes:**

- This endpoint queries D1 to load the current profile and active status.
- The response never includes the password hash.

## Update current user

### `PATCH /v1/me`

Update mutable fields on the authenticated user's profile.

**Authentication:** Bearer access token.

**Request body:**

At least one field must be provided. Unknown fields are rejected.

| Field             | Type           | Required | Rules                                                                                                       |
| ----------------- | -------------- | -------- | ----------------------------------------------------------------------------------------------------------- |
| `first_name`    | string         | No       | 1–100 characters after whitespace normalization; no control characters; cannot be null.                    |
| `last_name`     | string         | No       | 1–100 characters after whitespace normalization; no control characters; cannot be null.                    |
| `username`      | string         | No       | 3–30 characters; lowercase letters, digits, single interior hyphens; not reserved; cannot be null.        |
| `phone`         | string         | No       | 1–32 input characters; normalized to `+digits`; 8–15 digits; must not start with `0`; cannot be null. |
| `date_of_birth` | string or null | No       | `YYYY-MM-DD`; not in the future; year 1900 or later. Send `null` to clear it.                           |

**Example request:**

```bash
curl -X PATCH https://auth.thavarshan.com/v1/me \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "first_name": "Ada Augusta",
    "username": "ada-countess",
    "phone": "+14155559999",
    "date_of_birth": "1991-02-03"
  }'
```

**Success:** `200 OK`

Returns the updated `UserResponse`.

**Errors:**

| Status | Code                | Cause                                                      |
| ------ | ------------------- | ---------------------------------------------------------- |
| `401`  | `missing_token`     | Missing or empty `Authorization` header.                   |
| `401`  | `invalid_token`     | Invalid or expired access token, or user no longer exists. |
| `403`  | `account_inactive`  | User is deactivated.                                       |
| `409`  | `username_in_use`   | Username is already taken by another account.              |
| `413`  | `payload_too_large` | Body exceeds 16 KiB.                                       |
| `422`  | `validation_error`  | Empty body, invalid fields, or unknown fields.             |

**Notes:**

- Only `first_name`, `last_name`, `username`, `phone`, and `date_of_birth`
  are mutable. `username` is unique across accounts; re-submitting the
  current username is allowed.
- Email, password, roles, `is_active`, and `is_admin` cannot be changed here.
- An empty JSON object is rejected.
- Existing access and refresh tokens remain valid after a profile update.

## Assign user roles

### `PUT /v1/users/{user_id}/roles`

Replace the complete consumer-defined role list for a user. This endpoint does
not create a permission catalog or resolve permissions; consuming applications
define the meaning of each role. Assignment is restricted to administrators.

**Authentication:** Bearer access token for an account with `is_admin: true`.

**Request body:**

| Field   | Type            | Required | Rules |
| ------- | --------------- | -------- | ----- |
| `roles` | array of string | Yes      | Up to 50 unique role names. Each is 1–64 characters, starts with a letter, and contains lowercase letters, digits, `:`, `_`, or `-`. Input is trimmed and lowercased. An empty list clears all roles. |

```json
{"roles":["agent","channels:editor"]}
```

**Success:** `200 OK`, with the updated `UserResponse`.

When the role list changes, the service increments `token_version`, invalidating
the user's existing access tokens on their next check. A no-op assignment does
not revoke tokens.

**Errors:**

| Status | Code              | Cause |
| ------ | ----------------- | ----- |
| `401`  | `missing_token`   | Missing bearer access token. |
| `401`  | `invalid_token`   | Access token is invalid or expired. |
| `403`  | `admin_required`  | Caller is not an administrator. |
| `403`  | `account_inactive`| Target account is inactive. |
| `404`  | `user_not_found`  | Target user does not exist. |
| `422`  | `validation_error`| Invalid role list or unknown request fields. |

## Admin user management

All endpoints in this section require a bearer access token for a user whose
current database record has `is_admin: true`. Admin status is checked on each
request; a role claim alone does not grant administrative access. Non-admins
receive `403 admin_required`.

### `GET /v1/users`

List users, including inactive users. Results use forward-only keyset
pagination in ascending lexicographic `id` order, providing a deterministic
order without offset shifts when records are inserted or removed.

**Query parameters:**

| Parameter | Type | Default | Rules |
| --------- | ---- | ------- | ----- |
| `limit` | integer | `20` | Between 1 and 100. |
| `cursor` | UUID | none | Pass the previous response's `next_cursor` to continue after that user ID. |
| `email` | string | none | Exact email match, validated and normalized case-insensitively. |

The cursor is a position, not a snapshot: users inserted with IDs before the
cursor will not appear in later pages. An email-filtered result uses the same
page format.

**Success:** `200 OK`

```json
{
  "items": [
    {
      "id": "2e4902a9-e68e-4035-ab6f-6de966a6d7b1",
      "first_name": "Ada",
      "last_name": "Lovelace",
      "username": "ada-lovelace",
      "email": "ada@example.com",
      "phone": "+14155552671",
      "date_of_birth": "1990-01-02",
      "is_active": true,
      "is_admin": false,
      "roles": [],
      "email_verified_at": "2026-12-06T01:37:04Z",
      "phone_verified_at": null,
      "last_login_at": null,
      "created_at": "2026-12-06T01:36:59Z",
      "updated_at": "2026-12-06T01:37:04Z"
    }
  ],
  "limit": 20,
  "next_cursor": null
}
```

Each item is a full `UserResponse`. When another page is available,
`next_cursor` is the final item's ID; otherwise it is `null`.

### `GET /v1/users/{user_id}`

Return a user's public profile, including inactive accounts.

**Success:** `200 OK`, with a `UserResponse`.

### `PATCH /v1/users/{user_id}`

Update an account's profile and/or activation state. An empty body is rejected.
Profile fields use the same validation and normalization as `PATCH /v1/me`.

| Field | Type | Rules |
| ----- | ---- | ----- |
| `first_name`, `last_name` | string | Optional; 1–100 characters after normalization. |
| `username` | string | Optional; 3–30 characters, unique, normalized as described under [Username](#username). |
| `phone` | string | Optional; normalized international phone number. |
| `date_of_birth` | date or null | Optional; `null` clears it. |
| `is_active` | boolean | Optional; `false` deactivates and `true` reactivates. |
| `is_admin` | boolean | Optional; `true` promotes a user to permanent admin status. Existing admins cannot be demoted. |

Email, password, and roles cannot be changed through this endpoint. Use
`PUT /v1/users/{user_id}/roles` to assign roles. Once promoted, an admin cannot
be demoted, deactivated, or deleted. Deactivation increments `token_version`,
immediately invalidating existing access tokens at this service; login is
blocked and refresh tokens are rejected while the account is inactive.
Reactivation does not restore old access tokens.

**Success:** `200 OK`, with the updated `UserResponse`.

### `DELETE /v1/users/{user_id}`

Permanently delete a user and cascade-delete dependent sessions and
verification records. Permanent admins cannot be deleted.

**Success:** `204 No Content`.

**Common errors for admin user endpoints:**

| Status | Code | Cause |
| ------ | ---- | ----- |
| `401` | `missing_token` / `invalid_token` | Missing, invalid, or expired bearer access token. |
| `403` | `admin_required` | Caller is not an administrator. |
| `403` | `admin_protected` | Attempt to deactivate or delete a permanent admin. |
| `404` | `user_not_found` | Target user does not exist. |
| `409` | `username_in_use` | Username is already assigned to another account. |
| `422` | `validation_error` | Invalid query, body, or unknown field. |

## Change email address

### `POST /v1/me/email`

Request a change to the authenticated account's email address. The current
password is required. The existing address remains active until the new
address is confirmed.

**Authentication:** Bearer access token.

**Request body:**

| Field       | Type   | Required | Rules |
| ----------- | ------ | -------- | ----- |
| `new_email` | string | Yes      | Valid email address, normalized to lowercase. |
| `password`  | string | Yes      | The account's current password. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/me/email \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d "{\"new_email\":\"ada.new@example.com\",\"password\":\"$CURRENT_PASSWORD\"}"
```

**Success:** `202 Accepted`

```json
{
  "message": "Confirm the change using the verification link sent to the new address",
  "email_verification_sent": true
}
```

The service sends a verification message to the new address and a security
notice to the current address. A new request replaces any earlier pending
request for this account and invalidates its token. In development,
`email_verification_sent` is `false` because delivery is intentionally skipped.

**Errors:**

| Status | Code                   | Cause |
| ------ | ---------------------- | ----- |
| `401`  | `invalid_credentials`  | Current password is incorrect. |
| `401`  | `missing_token`        | Missing bearer access token. |
| `401`  | `invalid_token`        | Access token is invalid or expired. |
| `403`  | `account_inactive`     | Account is deactivated. |
| `429`  | `rate_limited`         | Too many email-change attempts from this IP or account. |
| `409`  | `email_in_use`         | Address belongs to another account. |
| `409`  | `email_unchanged`      | Address is already the account's current address. |
| `503`  | `email_delivery_failed`| Verification email could not be sent. |
| `422`  | `validation_error`     | Invalid body or email address. |

### `POST /v1/me/email/confirm`

Confirm the change using the one-time token sent to the new address. This
endpoint does not require a bearer token; possession of the high-entropy token
is the proof of access to that address.

**Request body:**

| Field   | Type   | Required | Rules |
| ------- | ------ | -------- | ----- |
| `token` | string | Yes      | The token from the email link. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/me/email/confirm \
  -H 'Content-Type: application/json' \
  -d "{\"token\":\"$EMAIL_CHANGE_TOKEN\"}"
```

**Success:** `200 OK`

```json
{"message":"Email address updated"}
```

Tokens are SHA-256 hashed at rest, expire after 24 hours, and are single-use.
The email address and `email_verified_at` are updated together only after
confirmation. The address is checked again at confirmation; if another account
claimed it in the meantime, the request returns `409 email_in_use` and leaves
the current email unchanged.

| Status | Code                        | Cause |
| ------ | --------------------------- | ----- |
| `400`  | `invalid_email_change_token`| Token is invalid, expired, or already used. |
| `409`  | `email_in_use`              | Address became unavailable before confirmation. |
| `429`  | `rate_limited`              | Verification attempt limit exceeded. |
| `422`  | `validation_error`          | Missing or malformed token. |

## Change password

### `POST /v1/me/password`

Change the authenticated user's password. The current password is required,
and the new password follows the registration strength policy.

**Authentication:** Bearer access token.

**Request body:**

| Field              | Type   | Required | Rules |
| ------------------ | ------ | -------- | ----- |
| `current_password` | string | Yes      | The account's current password. |
| `new_password`     | string | Yes      | 12–128 characters, at least three of lowercase, uppercase, digits, or symbols; common passwords are rejected. |

**Example request:**

```bash
curl -X POST https://auth.thavarshan.com/v1/me/password \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d "{\"current_password\":\"$CURRENT_PASSWORD\",\"new_password\":\"$NEW_PASSWORD\"}"
```

**Success:** `204 No Content`

**Errors:**

| Status | Code                  | Cause |
| ------ | --------------------- | ----- |
| `401`  | `invalid_credentials` | Current password is incorrect; the response is generic. |
| `401`  | `missing_token`       | Missing bearer access token. |
| `401`  | `invalid_token`       | Access token is invalid or expired. |
| `403`  | `account_inactive`    | Account is deactivated. |
| `422`  | `validation_error`    | Invalid body or new password does not meet policy. |
| `429`  | `rate_limited`        | Too many attempts from this IP or account; see `Retry-After`. |

Every successful password change revokes all refresh sessions and bumps the
token version, invalidating outstanding access tokens—including the token used
for this request—on their next check. The client must sign in again. A
best-effort security email is sent to the current email address.

## Delete current user

### `DELETE /v1/me`

Permanently delete the authenticated user's account.

**Authentication:** Bearer access token.

**Request body:** none.

**Example request:**

```bash
curl -X DELETE https://auth.thavarshan.com/v1/me \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

**Success:** `204 No Content`

**Errors:**

| Status  | Code                 | Cause                                                      |
| ------- | -------------------- | ---------------------------------------------------------- |
| `401` | `missing_token`    | Missing or empty `Authorization` header.                 |
| `401` | `invalid_token`    | Invalid or expired access token, or user no longer exists. |
| `403` | `account_inactive` | User is deactivated.                                       |
| `403` | `admin_protected`  | Permanent admin accounts cannot be deleted.                |

**Notes:**

- Deletion is permanent and cascades to sessions and email verification tokens.
- Outstanding access tokens fail their next check immediately because
  the account no longer exists (see [Token revocation](#token-revocation)).
- Admin accounts are protected by both the API and database triggers.
- Clients should clear local tokens after a successful deletion.

## JWKS

### `GET /.well-known/jwks.json`

Return the public Ed25519 keys used to verify access tokens.

**Authentication:** none.

**Request body:** none.

**Success:** `200 OK`

```json
{
  "keys": [
    {
      "kty": "OKP",
      "crv": "Ed25519",
      "x": "base64url-public-key",
      "kid": "key-id",
      "use": "sig",
      "alg": "EdDSA"
    }
  ]
}
```

**Headers:**

```http
Cache-Control: public, max-age=300
```

**Notes:**

- Includes the active signing key and any keys in
  `JWT_ADDITIONAL_PUBLIC_KEYS`.
- Consumers should select the key whose `kid` matches the JWT header.
- The endpoint is public and safe to cache.

## Data models

### `UserResponse`

| Field                 | Type           | Description                                     |
| --------------------- | -------------- | ----------------------------------------------- |
| `id`                | string         | User UUID.                                      |
| `first_name`        | string         | Normalized first name.                          |
| `last_name`         | string         | Normalized last name.                           |
| `username`          | string         | Unique public handle; generated at registration and editable via `PATCH /v1/me`. |
| `email`             | string         | Lowercase email address.                        |
| `phone`             | string         | Normalized `+digits` phone number.            |
| `date_of_birth`     | string or null | `YYYY-MM-DD`.                                 |
| `is_active`         | boolean        | Whether the account is active.                  |
| `is_admin`          | boolean        | Whether the account has permanent admin status. |
| `roles`             | array of string| Consumer-defined role names; empty by default.  |
| `email_verified_at` | string or null | UTC ISO 8601 timestamp.                         |
| `phone_verified_at` | string or null | Always `null` in v1.                          |
| `last_login_at`     | string or null | UTC ISO 8601 timestamp.                         |
| `created_at`        | string         | UTC ISO 8601 timestamp.                         |
| `updated_at`        | string         | UTC ISO 8601 timestamp.                         |

Admin accounts are protected by database triggers from deletion, deactivation,
and demotion. The admin flag is exposed in profile responses but is not included
in JWT claims. The separate `roles` list is consumer-defined and is included in
new access tokens.

### `UpdateProfileRequest`

| Field             | Type                    | Description                                     |
| ----------------- | ----------------------- | ----------------------------------------------- |
| `first_name`    | string or absent        | New normalized first name.                      |
| `last_name`     | string or absent        | New normalized last name.                       |
| `username`      | string or absent        | New lowercase handle; cannot be null.           |
| `phone`         | string or absent        | New normalized E.164 phone number.              |
| `date_of_birth` | string, null, or absent | New `YYYY-MM-DD` value, or `null` to clear. |

At least one field must be present.

### `UpdateRolesRequest`

| Field   | Type            | Description |
| ------- | --------------- | ----------- |
| `roles` | array of string | Complete replacement role list; up to 50 unique normalized names. Empty clears all roles. |

### `AdminUpdateUserRequest`

The optional `first_name`, `last_name`, `username`, `phone`, and
`date_of_birth` fields follow `UpdateProfileRequest`; it also accepts optional
boolean `is_active` and `is_admin` fields. All supplied fields are applied
together. `email`, `password`, and `roles` are not accepted. Setting
`is_admin: true` promotes the user permanently; an existing admin cannot be
demoted.

### `UserPageResponse`

| Field | Type | Description |
| ----- | ---- | ----------- |
| `items` | array of `UserResponse` | Current page in ascending user-ID order. |
| `limit` | integer | Requested page size (1–100). |
| `next_cursor` | string or null | Last returned user ID when another page is available. |

### `RegisterResponse`

| Field                       | Type             | Description                                              |
| --------------------------- | ---------------- | -------------------------------------------------------- |
| `user`                    | `UserResponse` | Newly created user.                                      |
| `email_verification_sent` | boolean          | `true` when email delivery was attempted successfully. |

### `TokenResponse`

| Field             | Type    | Description                                       |
| ----------------- | ------- | ------------------------------------------------- |
| `access_token`  | string  | Ed25519-signed JWT.                               |
| `refresh_token` | string  | Opaque single-use refresh token.                  |
| `token_type`    | string  | Always `Bearer`.                                |
| `expires_in`    | integer | Access-token lifetime in seconds. Always `900`. |

### `IntrospectResponse`

| Field      | Type           | Description                                      |
| ---------- | -------------- | ------------------------------------------------ |
| `active`   | boolean        | Whether the token is currently usable.           |
| `sub`      | string or null | User UUID when active.                           |
| `username` | string or null | Public username when active.                     |
| `ver`      | integer or null | Token version when active.                      |
| `exp`      | integer or null | Expiry Unix timestamp when active.              |

### `MessageResponse`

| Field       | Type   | Description                     |
| ----------- | ------ | ------------------------------- |
| `message` | string | Human-readable success message. |

### `ReadyResponse`

| Field      | Type                     | Description                                       |
| ---------- | ------------------------ | ------------------------------------------------- |
| `status`   | string                   | `"ready"` or `"not_ready"`.                       |
| `checks`   | object                   | Per-check `"ok"`/`"error"` results by dependency. |

### `ErrorResponse`

| Field             | Type            | Description                                      |
| ----------------- | --------------- | ------------------------------------------------ |
| `error.code`    | string          | Stable machine-readable error code.              |
| `error.message` | string          | Human-readable message.                          |
| `error.fields`  | array or absent | Validation errors: `{field, message}` objects. |

## Validation rules

### Names

- Leading and trailing whitespace is removed.
- Internal whitespace runs are collapsed to a single space.
- Empty names are rejected.
- Maximum length is 100 characters.
- Control characters are rejected.

### Email

- Must be a valid email address.
- Stored and looked up in lowercase.
- Must be unique.

### Username

- Generated at registration from the slug of the full name
  (`ada-lovelace`); collisions receive a `-2`, `-3`, ... suffix.
- Optional at `PATCH /v1/me`; cannot be set to `null`.
- 3–30 characters after trimming and lowercasing.
- Lowercase letters and digits only, joined by single hyphens; must not
  start or end with a hyphen. Underscores and other characters are
  rejected.
- Reserved handles are rejected (for example `admin`, `support`, `me`,
  `api`); generated candidates skip reserved values.
- Must be unique across accounts. The database enforces uniqueness.
- Not included in JWT claims.

### Phone

- Input may include `+`, digits, spaces, parentheses, hyphens, and dots.
- Non-digit characters are removed for storage.
- Stored as `+` followed by 8–15 digits.
- The first digit must not be `0`.
- Phone is not verified and is not used for login.

### Password

- Minimum 12 characters.
- Maximum 128 characters.
- Must contain at least three of:
  - Lowercase letter.
  - Uppercase letter.
  - Digit.
  - Symbol from ASCII punctuation.
- Known common passwords are rejected.

### Date of birth

- Optional.
- Must be a real calendar date in `YYYY-MM-DD`.
- Must not be in the future.
- Year must be 1900 or later.

## Tokens

### Access token

- Type: JWT.
- Algorithm: EdDSA / Ed25519.
- Lifetime: 15 minutes.
- Header: `alg`, `kid`, `typ`.
- Claims:

| Claim   | Meaning                   |
| ------- | ------------------------- |
| `sub` | User UUID.                |
| `iss` | Configured issuer.        |
| `aud` | Configured audience.      |
| `iat` | Issued-at Unix timestamp. |
| `exp` | Expiry Unix timestamp.    |
| `jti` | Random UUID.              |
| `ver` | User token version at issuance (revocation; see [Token revocation](#token-revocation)). |
| `roles` | Snapshot of the user's assigned roles at issuance; `[]` when none are assigned. |

Access tokens contain no personally identifiable information beyond the user
ID. Tokens issued before the roles claim was introduced may omit it; consumers
should treat a missing claim as an empty role list. Role assignment increments
`ver`: this service and `/v1/introspect` reject the old token, while consumers
that verify signatures offline can continue seeing the old role snapshot until
the token expires.

### Refresh token

- Opaque random string generated from 48 random bytes.
- Lifetime: 30 days from issue or rotation.
- Stored as a SHA-256 hex hash.
- Single-use.
- Rotation creates a replacement session in the same family.
- Reuse or concurrent use revokes the family.

### Email verification token

- Opaque random string generated from 32 random bytes.
- Lifetime: 24 hours.
- Stored as a SHA-256 hex hash.
- Single-use.
- Successful verification marks all unused tokens for the user as used.

## Observability

Security-relevant outcomes are emitted as structured log events with a
stable event name as the message, so they can be counted, filtered, and
alerted on in Workers Logs (or a Logpush export) without a scrape
endpoint. Every event carries the request ID (`request_id`) of the
request that produced it, matching the `X-Request-ID` response header
and the `http.request` access-log line.

| Event                        | Level   | Fields                                             | Meaning                                              |
| ---------------------------- | ------- | -------------------------------------------------- | ---------------------------------------------------- |
| `http.request`               | info    | `method`, `path`, `status`, `duration_ms`          | One access-log line per request.                     |
| `http.request_failed`      | error   | `method`, `path`, `error_type`                     | Unhandled exception while handling a request.        |
| `http.unhandled_error`     | error   | `method`, `path`, `error_type`                     | Unhandled exception rendered as `500`.               |
| `auth.login_succeeded`       | info    | `user_id`, `email_hash`                            | Login issued a token pair.                           |
| `auth.login_failed`          | warning | `reason`, `email_hash`, `user_id` (when known)     | `unknown_account`, `bad_password`, `account_inactive`, or `email_not_verified`. |
| `auth.refresh_reuse_detected` | warning | `reason`, `user_id`, `family_id`                  | Revoked refresh token reused or rotation race; the session family was revoked. |
| `email.delivery_failed`      | warning | `reason`                                           | `not_configured` (production credentials missing) or `transport_failed`. |
| `readiness.check_failed`     | warning | `check`, `error_type`                              | A `/ready` dependency check failed.                  |

Notes:

- `email_hash` is a SHA-256 fingerprint of the normalized email, so
  repeated failures against one account are groupable without storing
  the raw address.
- Passwords, access/refresh/verification tokens, and verification URLs
  are never logged outside development. The development-mode
  verification URL log remains the only exception.
- To count events in Workers Logs, filter on the event name (for
  example message contains `auth.login_failed`) and group by
  `reason` or `email_hash`.

## Webhooks

Account lifecycle events are delivered to configured consumer endpoints
as signed HTTP POSTs. Delivery is asynchronous and at-least-once via a
D1 outbox: events are persisted during the originating request and
sent by a scheduled handler that runs every minute.

**Configuration:** set `WEBHOOK_URLS` to a comma-separated list of
endpoint URLs. When unset or empty, no deliveries are queued.
Deliveries are attempted per URL independently, so the same event ID
appears in one delivery per endpoint.

**Event catalog:**

| Type                  | When                                                        | `data` contents                                  |
| --------------------- | ----------------------------------------------------------- | ------------------------------------------------ |
| `user.created`        | Registration completes (verification email sent).           | Public user profile (as in `UserResponse`).      |
| `user.verified`       | Email verification succeeds.                                | Public user profile.                             |
| `user.updated`        | Profile update or administrator update/role assignment succeeds. | Public user profile plus `changed_fields`.       |
| `user.deactivated`    | An administrator deactivates an account.                    | Public user profile plus `changed_fields`.       |
| `user.deleted`        | Account deletion succeeds.                                  | Final public user profile snapshot.              |
| `session.revoked`     | Logout (`scope: "session"`), logout-all (`scope: "all"`), or refresh-token reuse (`scope: "family"`). | `user_id`, `scope`, `family_id` (for session/family), `token_version` (for logout-all), and optional `reason`. |

**Payload envelope:**

```json
{
  "id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "type": "user.updated",
  "created_at": "2026-12-06T01:37:04Z",
  "data": { "...": "public user profile" }
}
```

The envelope `id` is the event ID: unique per event, stable across
retries and across endpoints. Consumers must dedupe on it (delivery is
at-least-once). `data.id` is the user ID.

**Signatures:** every delivery is Ed25519-signed with the active JWT
signing key over `"<timestamp>.<raw payload body>"`. Headers:

- `Auth-Webhook-Signature: t=<unix-seconds>,kid=<kid>,v1=<base64 signature>`
- `Auth-Webhook-Id: <event id>`
- `Auth-Webhook-Type: <event type>`
- `Content-Type: application/json`

Verify by selecting the public key whose `kid` matches from
`GET /.well-known/jwks.json` and checking the signature over
`f"{t}.{body}"`; reject timestamps far from your own clock. Key
rotation works as for access tokens: after rotation, older signatures
remain verifiable while the old key is published in the JWKS.

**Retries & retention:** failed deliveries (non-2xx or transport error)
retry with exponential backoff — 1m, 2m, 4m, 8m, 16m, 32m, 64m (capped at
24h) — up to 8 attempts, processed concurrently up to 5 at a time, then the
delivery is dead-lettered. State is kept in the `webhook_deliveries` table
(`pending`/`delivered`/`dead`, attempt count, next attempt, last error) and
outcomes are logged as `webhook.delivered`, `webhook.delivery_failed`, and
`webhook.delivery_dead` events. Delivered deliveries older than 14 days are
automatically purged.

## Account emails

In addition to the verification email, account notices are sent via
Resend:

| Kind              | When                                  |
| ----------------- | ------------------------------------- |
| welcome           | Email address verification succeeds.  |
| profile updated   | `PATCH /v1/me` succeeds.              |
| account deleted   | Account deletion succeeds.            |
| password changed | Password change succeeds.              |

Account notices are best-effort: if sending fails (for example email
is not configured in production), the operation still succeeds and the
failure is logged as `email.delivery_failed`. Verification and invitation
emails at account creation remain fail-and-rollback.

## Security headers

Successful and error responses include:

| Header                        | Value                                               |
| ----------------------------- | --------------------------------------------------- |
| `Cache-Control`             | `no-store` unless explicitly set by the endpoint. |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains`             |
| `Content-Security-Policy`   | `default-src 'none'; frame-ancestors 'none'`      |
| `Referrer-Policy`           | `no-referrer`                                     |
| `X-Content-Type-Options`    | `nosniff`                                         |
| `X-Frame-Options`           | `DENY`                                            |

JWKS responses set `Cache-Control: public, max-age=300`.

## CORS

CORS is deny-by-default. Allowed origins are configured with
`CORS_ALLOW_ORIGINS` as a comma-separated list of exact origins.

For allowed origins:

- `Access-Control-Allow-Origin` is set to the request origin.
- `Vary: Origin` is set.
- Allowed headers: `Authorization, Content-Type`.
- Allowed methods: `GET, POST, PATCH, DELETE, OPTIONS`.
- Preflight cache: 600 seconds.

Preflight requests return `204`. Disallowed origins do not receive CORS
headers.

The API does not use cookies or credentials.

## Rate limiting

Sensitive endpoints are rate limited in the application with fixed
windows backed by D1 counters (atomic upserts, shared across
workers). Every attempt counts, successful or not. Exceeding a limit
returns `429` with code `rate_limited` and a `Retry-After` header
(seconds until the current window resets):

| Endpoint          | Per IP | Per normalized email |
| ----------------- | ------ | -------------------- |
| `POST /v1/login`  | 10/min | 5/min                |
| `POST /v1/register` | 5/min | 5/min              |
| `POST /v1/refresh`  | 30/min | —                  |
| `POST /v1/verify-email` | 10/min | —              |
| `POST /v1/introspect` | 60/min | —                |
| Invitation create/resend and `POST /v1/password/setup` | 10/min | — |

Additionally, repeated login failures lock the account temporarily:
after 10 credential failures within 15 minutes, further login
attempts for that normalized email return `429` until the lockout
window ends. A successful login clears the failure counter.

- Client IP is read from `CF-Connecting-IP` (set by Cloudflare and not
  client-spoofable); `X-Forwarded-For` and similar client-supplied
  headers are ignored. IPs and emails are stored only as SHA-256
  hashes in counter keys.
- All limits are configurable via `RATE_LIMIT_*` environment variables
  (see the README environment table); invalid values fall back to the
  defaults above.
- Rate-limited requests are logged as `auth.rate_limited` events.
- WAF rules remain a useful outer layer, but brute-force protection
  no longer depends on them.

## Versioning

- Public auth endpoints are under `/v1`.
- Additive changes, such as new response fields, may be introduced within
  `/v1`.
- Breaking changes will use a new path version.
- There is no OpenAPI document; this reference is the contract.

## Out of scope

The following are not part of the v1 API:

- Password reset.
- Resend verification email.
- SMS or phone verification.
- MFA/TOTP.
- OAuth or social login.
- Bulk user operations.
- Idempotency keys.
- OpenAPI/Swagger UI.
