---
applyTo: "app/domains/**/models.py,app/domains/**/models/**/*.py,app/db/**/*.py,alembic/**"
---

# Database rules

## Engine & sessions
- Everything is `async`/`await`; no sync DB calls. Create the engine once in the app `lifespan` and `await engine.dispose()` on shutdown. One engine per process, never per request.
- `async_sessionmaker(engine, expire_on_commit=False)`; one `AsyncSession` per request, provided by a `get_db` dependency (`async with maker() as s: yield s`, rollback on error). Background tasks and scripts open their own session from the same sessionmaker; never reuse a request's session or share one across `asyncio.gather` tasks.
- A session holds a pooled connection from its first query until commit/rollback/close. Keep that window short:
  - Never `await` slow non-DB work (HTTP calls, file/S3 I/O, sleeps) while a transaction is open. Do it before the first query or after the commit.
  - Do the reads, then one commit; don't commit per row or leave a transaction idle.
  - Read-only use cases never write or flush, and end the transaction (rollback/close) as soon as results are loaded.
  - Never start a new session inside a service that already has one; pass the session down.
- Pool settings come from `settings` (sizes/timeouts are constants in `app/core/constants.py`; only `DATABASE_URL` is env): `pool_pre_ping=True`, `pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle` (needed behind a proxy/PgBouncer), plus a Postgres `statement_timeout`. Keep `(pool_size + max_overflow) × workers` under Postgres `max_connections`. Behind PgBouncer (transaction mode) set `prepared_statement_cache_size=0`.

## Queries (efficiency first)
- Do filtering, joining, sorting, grouping, counting, and aggregation in SQL, never by loading rows and processing them in Python. Use `WHERE`, `JOIN`, `GROUP BY`, `ORDER BY`, `LIMIT`, `COUNT/SUM`, window functions, and `EXISTS`.
- Never query inside a loop (N+1 or N×N). Fetch everything a use case needs in one or a few set-based queries, then assemble in memory by key (`dict` keyed by id):
  - Related rows for many parents: one query with a `JOIN`, or `WHERE parent_id = ANY(:ids)` / `.in_(ids)` — not one query per parent.
  - ORM relationships: `joinedload` for many-to-one/one-to-one, `selectinload` for collections. Set `lazy="raise"` on every relationship so an accidental lazy load fails loudly (it would also break under async).
  - Existence checks use `EXISTS`; counts use `COUNT(*)`, never `len(await ...all())`.
- Select only the columns needed (`select(User.id, User.email)` or `load_only(...)`) for list/summary endpoints; don't hydrate full entities to read two fields.
- Always bound result sets (`LIMIT`/pagination). Prefer keyset pagination on large tables; avoid `OFFSET` on big offsets and `COUNT(*)` on every page.
- Write in bulk: `insert().values([...])` or `session.execute(insert(Model), rows)`, `update()`/`delete()` statements, `on_conflict_do_update` for upserts, `RETURNING` to avoid a follow-up `SELECT`. Never loop `session.add` + `flush` per row.
- Push sorting and de-duplication to the DB (`ORDER BY`, `DISTINCT ON`). Python-side sorting/grouping is only for re-ordering rows already fetched in a single batch.
- Check the plan: before merging any non-trivial query, run `EXPLAIN (ANALYZE, BUFFERS)` on realistic data and confirm it uses the intended index (no sequential scan on a large table). Add or adjust indexes in a migration, not ad hoc.
- Put each query once in a repository method with a descriptive name (`list_orders_with_items_for_user`); services compose repository methods, never build queries.

## Models
- Define `Base` with `MetaData(naming_convention=...)` for `ix`/`uq`/`ck`/`fk`/`pk` so constraint names are deterministic.
- Use `Mapped[T]` + `mapped_column`. UUID primary keys named `id`, generated with `uuid.uuid7` (stdlib, Python 3.14) as the default; v7 leaks creation time, so don't use ids as secrets.
- Timestamps are timezone-aware: `DateTime(timezone=True)` with `server_default=func.now()`; `updated_at` adds `onupdate=func.now()` (bulk Core updates bypass ORM `onupdate`). Never use naive `datetime.utcnow()`.
- `unique=True` already creates an index; don't also set `index=True` on the same column.
- Index every foreign-key column and any column used in `WHERE`/`ORDER BY`/`JOIN`; use composite indexes matching the query's filter + sort order. Declare relationships (with `lazy="raise"`) and constraints explicitly.
- Soft delete (only if required): `deleted_at` + a partial unique index `WHERE deleted_at IS NULL`; filter it in the repository.

```python
class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
```

## Migrations (Alembic — add with `uv add alembic` when first needed)
- Async `env.py`: `target_metadata = Base.metadata`, `compare_type=True`, import every model, take the URL from `settings` (not `alembic.ini`).
- Review every autogenerated migration by hand (renames become drop+add; server defaults and enums are missed). Never edit an applied migration — add a new one.
- Zero-downtime: expand/contract. Add nullable column → backfill in batches → add constraint. Use `CREATE INDEX CONCURRENTLY`, `NOT VALID` then `VALIDATE`, and set `lock_timeout`. Never drop/rename a column in the same release that stops using it.
- CI runs `alembic upgrade head` on a real Postgres and `alembic check` to catch model/migration drift.
