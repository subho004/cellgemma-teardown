---
applyTo: "app/domains/**/service.py,app/domains/**/service/**/*.py,app/domains/**/repository.py,app/domains/**/repository/**/*.py,app/core/exceptions.py"
---

# Services, repositories & errors

## Structure (domain-first, grow files into folders)
- Each business domain is a folder `app/domains/<domain>/` (see **Layout & layers** in the main guide). Start flat: `service.py` and `repository.py` in the domain. Don't pre-create sub-folders (YAGNI).
- Split trigger: a file nears ~300 lines, mixes unrelated use cases, or needs its own helpers/DTOs. Then turn that one file into a folder of the same name, inside the same domain (namespace packages, no `__init__.py`):

```
app/domains/user/service/
├── user_service.py          # public facade: orchestrates, owns the transaction
├── registration_service.py  # one concern per file, class-based, deps via __init__
└── password_service.py
```

- Routes depend only on the facade (`UserService`); sub-services are internal to the folder. Sub-services receive the shared session and never commit: the facade commits once.
- Split the repository the same way (`repository/`) only when it splits; keep it one folder per domain, never a shared cross-domain repository.
- Helpers used by one domain stay in that domain's `helpers.py`. Helpers needed by ≥ 2 domains move to `utils/`, grouped by concern (`utils/pagination.py`, `utils/hashing.py`, `utils/dates.py`): pure, stateless, no DB/HTTP/I/O. Anything needing the session, settings, or a repository is a service, not a util.
- **Cross-domain rule:** one domain never imports another domain's `repository` or `models`; it calls that domain's `service` (facade). Depend on facades, not sub-services, to avoid circular imports. If two domains need each other, extract the shared piece into a third domain or `utils/`.
- Add a new domain by creating `app/domains/<domain>/`, then include its router in `app/api/v1/router.py`. Layer-direction contracts in `pyproject.toml` apply to every domain automatically (wildcard).

## Transactions (service owns the unit of work)
- The session dependency only yields a session and rolls back on error. It never commits.
- A service method is one use case and calls `await session.commit()` exactly once on success. Repositories only query, `add`, and `flush` — they never commit.
- A use case spanning several repositories shares one session, so it is one transaction.
- Catch `IntegrityError` around the commit/flush in the service and map it to a typed error. Never leak SQL text.

```python
async def create(self, data: UserCreate) -> UserResponse:
    try:
        user = await self._repo.add(data)
        await self._session.commit()
    except IntegrityError as exc:
        logger.exception("DB constraint violation creating user")
        raise ConflictError("User already exists") from exc
    return UserResponse.model_validate(user)
```

- Repositories return ORM models or domain objects, never schemas or responses. Keep them thin; don't expose raw query builders to routes.
- Never share one `AsyncSession` across `asyncio.gather` tasks.

## Errors
- Raise only `AppError` subclasses from `app/core/exceptions.py`. `AppError` is the single sanctioned `HTTPException` subclass (Ruff bans importing `HTTPException` elsewhere), converted to the standard response shape by registered handlers.
- Available: `BadRequestError` 400 · `UnauthorizedError` 401 · `ForbiddenError` 403 · `NotFoundError` 404 · `ConflictError` 409 · `UnprocessableEntityError` 422 · `TooManyRequestsError` 429 · `ServiceUnavailableError` 503.
- Domain errors subclass the closest one with a fixed, client-safe message; add them to `exceptions.py`.
- Return the same 404 for "not found" and "not yours" so ids can't be enumerated. Never include internal detail in a message.
- Don't add per-route `try/except` for these: validation errors (422) and unhandled exceptions (logged, generic 500) are already handled globally.
- Log internals with `logger.exception(...)` before raising the safe error.
