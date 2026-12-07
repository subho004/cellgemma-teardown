---
applyTo: "app/api/**/*.py,app/domains/**/router.py,app/domains/**/schemas.py,app/domains/**/schemas/**/*.py,utils/response.py"
---

# API rules

## Routes
- A route validates input → calls a service → returns a response. No DB queries or business logic.
- Each domain owns its `router.py` (no prefix version inside it); `app/api/v1/router.py` includes it. Every router is mounted under `/api/v1` (next: `/api/v2`) via `include_router(prefix=...)`; never expose an unversioned path.
- Every router has `tags`; every route has `summary`, `response_model`, and `responses={...}` for its error codes.
- Never change an existing response shape in place; add a new version. Deprecate with `deprecated=True`.
- Don't return a hand-built `JSONResponse` from a route: it skips `response_model` validation and OpenAPI. Return `success(...)` (an `APIResponse[T]`) and declare `response_model=APIResponse[T]`.
- `success_response` / `error_response` (which return `JSONResponse`) are for exception handlers and routes with no model (e.g. health).

```python
@router.get("/users/{user_id}/user", response_model=APIResponse[UserResponse])
async def get_user(user_id: UUID, service: UserServiceDep) -> APIResponse[UserResponse]:
    return success(data=await service.get_by_id(user_id), message="User retrieved")
```

## URLs
- A path must never end with a path parameter (`/{id}`, `/{user_id}`). End with a resource word so the network tab is readable without decoding the id. Put the id in the middle, followed by the resource or action.
- Good: `GET /api/v1/users/{user_id}/user`, `GET /api/v1/users/{user_id}/profile`, `GET /api/v1/orders/{order_id}/items`, `POST /api/v1/users/{user_id}/deactivate`.
  Bad: `/api/v1/users/{user_id}`, `/api/v1/orders/{order_id}`.
- A single resource with no natural sub-word ends with its own name or `details`: `/api/v1/users/{user_id}/user`.
- Segments are lowercase kebab-case. Public ids are UUIDs, never sequential integers.

## Status codes
201 created · 204 no content · 400 bad request · 401 unauthenticated · 403 forbidden · 404 not found · 409 conflict · 422 validation · 429 rate limited · 500 internal. Raise `AppError` subclasses; never hand-pick codes in services.

## Pagination
- Every list endpoint paginates and caps size: `page_size: int = Query(20, ge=1, le=100)`. Never return an unbounded set.
- No shared pagination utility exists yet. Create `utils/pagination.py` (`PaginatedResponse[T]`) with the first list endpoint, then reuse it.
- Default to offset pagination only for small bounded lists; use keyset (cursor) pagination for large or growing tables and return `next_cursor` + `has_more`.

## Schemas
- Suffix by purpose: `UserCreate`, `UserUpdate`, `UserResponse`, `UserInDB`.
- Request models: `model_config = ConfigDict(extra="forbid")`. Response models: `from_attributes=True`.
- Use constrained types (`EmailStr`, `Field(min_length=..., max_length=...)`) instead of manual checks; bound every string and list length.
- Secrets are `SecretStr`. Schemas never import ORM models or services.

## Unsafe creates
- POST endpoints with side effects that clients may retry (payments, orders) accept an `Idempotency-Key` header, store it under a unique constraint, and replay the stored response.
