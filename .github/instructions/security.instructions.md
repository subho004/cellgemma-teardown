---
applyTo: "app/**/*.py,main.py"
---

# Security rules (OWASP API Top 10)

## AuthN / AuthZ
- Default-deny: every route has an auth `Depends()` unless explicitly public. Check object ownership in the service (`WHERE id = :id AND owner_id = :uid`).
- Take the user id from the verified token, never from the body or query.
- Hash passwords with Argon2id (`pwdlib[argon2]`). On login, hash a dummy when the user doesn't exist, return one generic "invalid credentials" error, and rate-limit the endpoint.
- JWT: use PyJWT with a pinned `algorithms=[...]`; validate `exp`, `iss`, `aud`, `sub`; never accept `alg=none`. Access tokens ≤ 15 min; refresh tokens are opaque, stored hashed, rotated, and revocable. Keys come from the secret store with `kid`-based rotation.

## Perimeter
- CORS: explicit origins from settings; restrict methods/headers; never `*` with `allow_credentials=True`. In non-dev environments an empty/`*` origin list must fail startup.
- Rate-limit globally and more strictly on auth/OTP/reset endpoints; back counters with Redis (per-process counters multiply with workers); return 429 with `Retry-After`.
- Add security headers (`X-Content-Type-Options: nosniff`, `Strict-Transport-Security`, `Referrer-Policy`, `Cache-Control: no-store` on authenticated responses) and `TrustedHostMiddleware`.
- Disable `/docs`, `/redoc`, `/openapi.json` when `settings.env == "production"`; never run `debug=True` in production.
- Cap request body size, list lengths, string lengths, and `page_size`.

## Secrets & config
- Only credentials and per-deployment values are env vars (`.env`); limits, TTLs, and other tunables are constants in `app/core/constants.py` exposed via `settings`. Never put a secret in constants.
- Secrets are `SecretStr` in `Settings`, come only from env/secret manager, and have no insecure defaults: in production, startup fails if a required secret is missing. `.env` is git-ignored; `.env.sample` is committed.
- Add an `env` field (`development`/`staging`/`production`) and branch security behavior on it, not on `debug`.

## SSRF & uploads
- Fetch user-supplied URLs only after an allowlist check of scheme and host; resolve DNS and block private, loopback, and link-local ranges (incl. `169.254.169.254`); disable or re-validate redirects.
- Uploads: enforce size cap, extension + MIME allowlist, and magic-byte check; generate server-side filenames; store in object storage or outside the web root. Never trust `filename` or `Content-Type`.

## Supply chain
- Install with `uv sync --locked`; CI runs `uv audit --locked --preview-features audit-command` (OSV-backed; needs uv ≥ 0.13). Fix or upgrade a flagged package; ignore an advisory only with `--ignore-until-fixed <ID>` plus a dated reason in the PR. Not set up yet (add when asked): a secret scanner (gitleaks) and Dependabot for `uv` and GitHub Actions.
- Security-critical code (authz, token validation) must have pytest tests (authz allowed/denied/ownership cases, invalid/expired tokens).
