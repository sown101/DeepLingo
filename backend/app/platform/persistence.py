import copy
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from typing import Any, Callable, Iterator, TypeVar

# Request-scoped read cache for shared content (videos, transcripts, segments, Concepts ...).
# One learner request re-reads the same rows through several services; within a request
# they are a snapshot. The cache exists only inside `request_read_cache()` (the API
# middleware), so workers and scripts always read through. Any other query on a table
# (a write, or an uncached read) drops that table's cached entries.
_request_cache: ContextVar[dict | None] = ContextVar("v3_request_read_cache", default=None)
_inside_cached_read: ContextVar[bool] = ContextVar("v3_inside_cached_read", default=False)

F = TypeVar("F", bound=Callable[..., Any])


@contextmanager
def request_read_cache() -> Iterator[dict]:
    token = _request_cache.set({})
    try:
        yield _request_cache.get()
    finally:
        _request_cache.reset(token)


def cached_read(method: F) -> F:
    """Memoize a pure read of shared content for the current request (deep copies out)."""

    @wraps(method)
    def wrapper(self, *args, **kwargs):
        cache = _request_cache.get()
        if cache is None:
            return method(self, *args, **kwargs)
        key = (self.table_name, method.__name__, repr(args), repr(sorted(kwargs.items())))
        if key in cache:
            return copy.deepcopy(cache[key])
        token = _inside_cached_read.set(True)
        try:
            value = method(self, *args, **kwargs)
        finally:
            _inside_cached_read.reset(token)
        cache[key] = copy.deepcopy(value)
        return value

    return wrapper  # type: ignore[return-value]


class V3Repository:
    schema = "v3"
    table_name: str

    def __init__(self, client: Any):
        self.client = client

    @property
    def qualified_table_name(self) -> str:
        return f"{self.schema}.{self.table_name}"

    def table(self) -> Any:
        cache = _request_cache.get()
        if cache is not None and not _inside_cached_read.get():
            for key in [key for key in cache if key[0] == self.table_name]:
                del cache[key]
        if hasattr(self.client, "schema"):
            return self.client.schema(self.schema).table(self.table_name)
        return self.client.table(self.qualified_table_name)



PAGE_SIZE = 1000  # PostgREST returns at most this many rows per request, whatever `limit` asks for


def fetch_pages(query: Any, limit: int) -> list[dict]:
    """Rows of `query` in pages of PAGE_SIZE, until a short page or `limit` rows. Order the query first when the
    result must not depend on the store's own order."""
    rows: list[dict] = []
    while len(rows) < limit:
        start = len(rows)
        size = min(PAGE_SIZE, limit - start)
        page = query.range(start, start + size - 1).execute().data or []
        rows.extend(page)
        if len(page) < size:
            break
    return rows


def select_rows(client: Any, table: str, columns: str, *, filters: dict[str, str], limit: int = 5000,
                in_filter: tuple[str, list[str]] | None = None, schema: str = "v3") -> list[dict]:
    """Plain filtered read used by per-module data exports; every filter is an equality."""
    query = (client.schema(schema).table(table) if hasattr(client, "schema")
             else client.table(f"{schema}.{table}")).select(columns)
    for column, value in filters.items():
        query = query.eq(column, value)
    if in_filter is not None:
        column, values = in_filter
        if not values:
            return []
        query = query.in_(column, values)
    return fetch_pages(query, limit)


def unexpired(rows: list[dict]) -> list[dict]:
    """M1 S7b: rows whose `expires_at` has not passed (retained data is exported only while kept)."""
    from datetime import UTC, datetime
    now = datetime.now(UTC)
    return [row for row in rows if not row.get("expires_at")
            or datetime.fromisoformat(str(row["expires_at"]).replace("Z", "+00:00")) > now]
