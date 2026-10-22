"""PostgreSQL adapter of the M2.3c enforce cleanup: reads and deletes only the rows of `v3.ai_budget_scopes` and
`v3.ai_cost_calls`. Reads return the full cost row (money as float, times as ISO text) so the evidence can reconcile
after the delete. Every write names the row id and, for a call, its scope, so one call is never removed by a broader
match. Also checks that the PostgREST channel and the PostgreSQL channel point at the same Supabase project.
"""
from __future__ import annotations

import re
from typing import Any

from scripts.platform.ai_cost_enforce_gate import SCOPE_KINDS

_PROJECT_REF = re.compile(r"^[a-z0-9]{20}$")
_SUPABASE_HOST = re.compile(r"(?:^|\.)([a-z0-9]{20})\.supabase\.co$")

CALL_COLUMNS = (
    "id, scope_id, work_key, kind, provider, model, price_version, state, reserved_usd, charged_usd, actual_usd, "
    "late_actual_usd, bound_violation, settle_conflict, http_status, prompt_tokens, output_tokens, total_tokens, "
    "requested_at, expires_at, closed_at"
)


def _plain(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in row.items():
        if value is None or isinstance(value, (bool, int)):
            out[key] = value
        elif hasattr(value, "isoformat"):
            out[key] = value.isoformat()
        elif isinstance(value, (float, str)):
            out[key] = value
        else:
            out[key] = float(value) if key.endswith("_usd") else str(value)
    for key in ("id", "scope_id", "work_key"):
        if out.get(key) is not None:
            out[key] = str(out[key])
    return out


class BudgetRows:
    def __init__(self, conn: Any):
        self._conn = conn

    def _rows(self, sql: str, params: tuple) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            names = [d[0] for d in cur.description]
            return [_plain(dict(zip(names, row))) for row in cur.fetchall()]

    def read_state(self) -> dict[str, Any]:
        # Row locks held until the transaction ends: a settle cannot change a scope between its evidence and its delete.
        rows = self._rows("select id, kind, scope_key, cap_usd, locked_at, lock_reason from v3.ai_budget_scopes "
                          "where kind = any(%s) for update", (list(SCOPE_KINDS),))
        return {"scopes": {r.pop("id"): {"kind": r["kind"], "scope_key": r["scope_key"], "cap_usd": r["cap_usd"],
                                         "locked_at": r["locked_at"], "lock_reason": r["lock_reason"]}
                           for r in rows}}

    def read_calls(self, scope_id: str) -> list[dict[str, Any]]:
        return self._rows(f"select {CALL_COLUMNS} from v3.ai_cost_calls where scope_id = %s::uuid for update", (scope_id,))

    def delete_call(self, scope_id: str, call_id: str) -> int:
        with self._conn.cursor() as cur:
            cur.execute("delete from v3.ai_cost_calls where id = %s::uuid and scope_id = %s::uuid", (call_id, scope_id))
            return cur.rowcount

    def delete_scope(self, scope_id: str) -> int:
        with self._conn.cursor() as cur:
            cur.execute("delete from v3.ai_budget_scopes where id = %s::uuid", (scope_id,))
            return cur.rowcount


_DSN_PAIR = re.compile(r"(\w+)\s*=\s*('(?:[^'\\]|\\.)*'|\S+)")


def _parse_dsn(dsn: str) -> dict[str, str]:
    """libpq keyword/value pairs; values may be single-quoted. Only the keys this module reads matter."""
    params = {}
    for key, value in _DSN_PAIR.findall(dsn):
        params[key] = value[1:-1].replace("\\'", "'") if value.startswith("'") else value
    return params


def dsn_project_ref(dsn: str) -> str | None:
    """The Supabase project a PostgreSQL connection string points at: from its host (`db.<ref>.supabase.co`) or, for the
    pooler, from its user (`postgres.<ref>`). None when neither names a project."""
    params = _parse_dsn(dsn)
    host = params.get("host", "")
    match = _SUPABASE_HOST.search(host)
    if match:
        return match.group(1)
    user = params.get("user", "")
    if "." in user and _PROJECT_REF.match(user.rsplit(".", 1)[1]):
        return user.rsplit(".", 1)[1]
    return None


def url_project_ref(url: str) -> str | None:
    """The Supabase project of a PostgREST base URL (`https://<ref>.supabase.co`)."""
    match = re.match(r"^https://([^/:]+)", url.strip())
    if not match:
        return None
    found = _SUPABASE_HOST.search(match.group(1))
    return found.group(1) if found else None


def same_project(supabase_url: str, dsn: str, project_ref: str) -> None:
    """Both channels must name the expected project. Raises SystemExit naming the first mismatch; nothing is read or
    written once it raises."""
    url_ref, dsn_ref = url_project_ref(supabase_url), dsn_project_ref(dsn)
    if url_ref != project_ref:
        raise SystemExit(f"the PostgREST URL is for project {url_ref!r}, expected {project_ref!r}")
    if dsn_ref != project_ref:
        raise SystemExit(f"the PostgreSQL connection is for project {dsn_ref!r}, expected {project_ref!r}")
