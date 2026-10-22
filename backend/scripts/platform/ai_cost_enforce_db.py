"""PostgreSQL adapter of the M2.3c enforce cleanup: reads and deletes only the rows of `v3.ai_budget_scopes` and
`v3.ai_cost_calls`. Every write names the row id and, for a call, its scope, so one call is never removed by a
broader match. Each call of this module is one statement; the caller decides what to do with a count other than one.
"""
from __future__ import annotations

from typing import Any

from scripts.platform.ai_cost_enforce_gate import SCOPE_KINDS


class BudgetRows:
    def __init__(self, conn: Any):
        self._conn = conn

    def read_state(self) -> dict[str, Any]:
        with self._conn.cursor() as cur:
            cur.execute("select id::text, kind, scope_key::text from v3.ai_budget_scopes where kind = any(%s)",
                        (list(SCOPE_KINDS),))
            return {"scopes": {sid: {"kind": kind, "scope_key": key} for sid, kind, key in cur.fetchall()}}

    def read_calls(self, scope_id: str) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute("select id::text, work_key::text, state from v3.ai_cost_calls where scope_id = %s::uuid",
                        (scope_id,))
            return [{"id": cid, "work_key": key, "state": state} for cid, key, state in cur.fetchall()]

    def delete_call(self, scope_id: str, call_id: str) -> int:
        with self._conn.cursor() as cur:
            cur.execute("delete from v3.ai_cost_calls where id = %s::uuid and scope_id = %s::uuid",
                        (call_id, scope_id))
            return cur.rowcount

    def delete_scope(self, scope_id: str) -> int:
        with self._conn.cursor() as cur:
            cur.execute("delete from v3.ai_budget_scopes where id = %s::uuid", (scope_id,))
            return cur.rowcount
