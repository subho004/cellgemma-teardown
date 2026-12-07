## What & why

<!-- One or two sentences. -->

## Checks

- [ ] `ruff check`, `ruff format --check`, `mypy`, `lint-imports`, and `pytest` pass
- [ ] New or changed behavior has pytest tests (plus e2e / Chrome check if the change type needs it)

## Map impact

Does this change (including a bug fix) do any of the following? If so, `.github/REPO_MAP.md` must be updated in this PR.

- [ ] adds/removes a dependency (not a version bump)
- [ ] adds a migration or changes tables, columns, or indexes
- [ ] changes the public API contract (route, request/response shape, status code)
- [ ] adds a module/folder/layer or moves code across layers
- [ ] changes a layer boundary
- [ ] adds a config/env var, or changes Docker/CI
- [ ] adds an external call (HTTP client, queue, cache, third-party SDK)
- [ ] changes auth, transaction, or session behavior

Map impact: <!-- updated | none, because ... (also add commit trailer `Map-Impact: none - <reason>`) -->
