"""Offline unit tests for `scripts/platform/verify_m2_3c_dev_package.py`.

Covers:
1. Preflight blocks any deviation (missing prerequisite migration, SECURITY DEFINER, search_path, return type,
   args, language, full constraint mismatch, grants mismatch, active apply session, or fixture residue).
2. Post-apply and uncertain COMMIT reconciliation (`reconcile`) use the exact same full state inspection:
   - `SAFE_TO_RETRY_APPLY` only when old session is gone, ledger has no 20261021150000, and definitions match BASE.
   - `COMMIT_CONFIRMED_PROCEED_TO_POST_APPLY` only when old session is gone, ledger has 20261021150000, and
     definitions match M23C.
   - Any other state (active session, partial apply, drift) fails closed.
3. Cleanup verification checks by tracked fixture IDs and fixture markers (`m23c`, `m23c-check`, claim token),
   treating whole-table counts as supplementary information only.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from scripts.platform import verify_m2_3c_dev_package as pkg


def _make_fake_conn(
    *,
    active_sessions: list[tuple[int, str]] | None = None,
    prereqs: tuple[bool, bool, bool, bool] = (True, True, True, False),
    m23c_rows: list[tuple[str, str]] | None = None,
    constraint_def: str | None = None,
    prosrc: str | None = None,
    prosecdef: bool = False,
    proconfig: list[str] | None = None,
    lanname: str = "plpgsql",
    args: str = pkg.EXPECTED_RPC_ARGS,
    result_type: str = pkg.EXPECTED_RPC_RESULT,
    has_acl: bool = True,
    grants: tuple[bool, bool, bool, bool] = (False, False, False, True),
    fixture_residue: tuple[int, int, int, int, int] = (0, 0, 0, 0, 0),
    table_counts: tuple[int, int, int, int, int] = (10, 20, 5, 10, 100),
):
    exp = pkg.expected_definitions()
    c_def = constraint_def if constraint_def is not None else exp["base_constraint"]
    p_src = prosrc if prosrc is not None else exp["base_prosrc"]
    p_cfg = proconfig if proconfig is not None else list(pkg.EXPECTED_RPC_PROCONFIG)
    m_rows = m23c_rows if m23c_rows is not None else ([("20261021150000", "ai_budget_failure_codes_m2_3c")] if prereqs[3] else [])

    class FakeCursor:
        def __init__(self):
            self._rows: list[Any] = []

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def execute(self, query: str, params: Any = None):
            q = " ".join(query.split())
            if "FROM pg_stat_activity" in q:
                self._rows = list(active_sessions or [])
            elif "AS m1s2_ok" in q:
                self._rows = [prereqs]
            elif "WHERE version = '20261021150000' OR name = 'ai_budget_failure_codes_m2_3c'" in q:
                self._rows = list(m_rows)
            elif "FROM pg_constraint c" in q:
                self._rows = [("c", True, c_def)]
            elif "FROM pg_proc p" in q:
                self._rows = [(p_src, prosecdef, p_cfg, lanname, args, result_type, has_acl)]
            elif "has_function_privilege('public'" in q:
                self._rows = [grants]
            elif "WHERE id = ANY(" in q:
                self._rows = [fixture_residue]
            elif "select (select count(*) from v3.videos)" in q:
                self._rows = [table_counts]
            else:
                self._rows = [(1,)]

        def fetchone(self):
            return self._rows[0] if self._rows else None

        def fetchall(self):
            return list(self._rows)

    class FakeConn:
        autocommit = True

        def set_session(self, **kwargs):
            pass

        def cursor(self):
            return FakeCursor()

        def close(self):
            pass

    return FakeConn()


def test_preflight_accepts_only_exact_base_and_rejects_every_deviation():
    exp = pkg.expected_definitions()
    # 1. Exact BASE passes
    conn = _make_fake_conn()
    state = pkg.inspect_state(conn)
    assert state["overall"] == "BASE"
    assert state["problems"] == []

    # 2. Missing prerequisite migration fails
    s = pkg.inspect_state(_make_fake_conn(prereqs=(True, True, False, False)))
    assert s["overall"] == "DRIFT_OR_INVALID"
    assert any("Prerequisite migrations missing" in p for p in s["problems"])

    # 3. SECURITY DEFINER fails
    s = pkg.inspect_state(_make_fake_conn(prosecdef=True))
    assert s["overall"] == "DRIFT_OR_INVALID"
    assert any("SECURITY INVOKER" in p for p in s["problems"])

    # 4. search_path drift fails
    s = pkg.inspect_state(_make_fake_conn(proconfig=["search_path=v3"]))
    assert s["overall"] == "DRIFT_OR_INVALID"
    assert any("proconfig mismatch" in p for p in s["problems"])

    # 5. Return type or args drift fails
    s = pkg.inspect_state(_make_fake_conn(result_type="jsonb"))
    assert s["overall"] == "DRIFT_OR_INVALID"
    assert any("return type mismatch" in p for p in s["problems"])

    # 6. Constraint missing a base code (still has no budget codes!) fails
    truncated_con = exp["base_constraint"].replace(", 'retry_exhausted'::text", "")
    s = pkg.inspect_state(_make_fake_conn(constraint_def=truncated_con))
    assert s["overall"] == "DRIFT_OR_INVALID"
    assert s["constraint_state"] == "DRIFT"

    # 7. Grants drift (e.g. public or authenticated granted execute) fails
    s = pkg.inspect_state(_make_fake_conn(grants=(False, False, True, True)))
    assert s["overall"] == "DRIFT_OR_INVALID"
    assert any("grants mismatch" in p for p in s["problems"])

    # 8. Pre-existing fixture residue fails
    s = pkg.inspect_state(_make_fake_conn(fixture_residue=(1, 0, 0, 0, 0)))
    assert s["overall"] == "DRIFT_OR_INVALID"
    assert any("Fixture residue non-zero" in p for p in s["problems"])


def test_reconcile_and_post_apply_enforce_unified_full_checks():
    exp = pkg.expected_definitions()

    # 1. Clean BASE -> SAFE_TO_RETRY_APPLY
    res = pkg.reconcile_uncertain_commit(_make_fake_conn())
    assert res["decision"] == "SAFE_TO_RETRY_APPLY"

    # 2. Clean M23C_APPLIED -> COMMIT_CONFIRMED_PROCEED_TO_POST_APPLY
    applied_conn = _make_fake_conn(
        prereqs=(True, True, True, True),
        constraint_def=exp["m23c_constraint"],
        prosrc=exp["m23c_prosrc"],
    )
    res = pkg.reconcile_uncertain_commit(applied_conn)
    assert res["decision"] == "COMMIT_CONFIRMED_PROCEED_TO_POST_APPLY"

    # 3. Active m23c-migration-apply session -> STOP
    active_conn = _make_fake_conn(active_sessions=[(4321, "active")])
    with pytest.raises(pkg.VerificationFailed, match="ACTIVE_APPLY_SESSION"):
        pkg.reconcile_uncertain_commit(active_conn)

    # 4. Partial state: DDL is M23C but ledger row 20261021150000 is missing -> STOP
    partial_conn = _make_fake_conn(
        prereqs=(True, True, True, False),
        constraint_def=exp["m23c_constraint"],
        prosrc=exp["m23c_prosrc"],
    )
    with pytest.raises(pkg.VerificationFailed, match="PARTIAL_OR_MISMATCH"):
        pkg.reconcile_uncertain_commit(partial_conn)

    # 5. Partial state: ledger row exists but RPC is still BASE -> STOP
    partial_conn2 = _make_fake_conn(
        prereqs=(True, True, True, True),
        constraint_def=exp["m23c_constraint"],
        prosrc=exp["base_prosrc"],
    )
    with pytest.raises(pkg.VerificationFailed, match="PARTIAL_OR_MISMATCH"):
        pkg.reconcile_uncertain_commit(partial_conn2)


def test_verify_cleanup_uses_fixture_ids_and_markers_not_whole_table_counts(tmp_path):
    manifest = tmp_path / "it-m23c-manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "tracked_ids": {
                    "videos": ["aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"],
                    "video_work_intents": ["bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"],
                    "video_region_preparations": [],
                    "video_transcripts": [],
                    "transcript_segments": [],
                }
            }
        ),
        encoding="utf-8",
    )

    # Non-zero whole-table counts (e.g. 50 videos, 120 intents) but 0 fixture residue -> PASS
    conn_clean = _make_fake_conn(fixture_residue=(0, 0, 0, 0, 0), table_counts=(50, 120, 15, 50, 800))
    out = pkg.verify_cleanup(conn_clean, manifest_path=manifest)
    assert out["clean"] is True
    assert out["fixture_residue"] == {
        "videos": 0,
        "video_work_intents": 0,
        "video_region_preparations": 0,
        "video_transcripts": 0,
        "transcript_segments": 0,
    }
    assert out["supplementary_table_counts"]["videos"] == 50

    # Any leaked fixture row -> FAIL
    conn_dirty = _make_fake_conn(fixture_residue=(0, 1, 0, 0, 0), table_counts=(50, 121, 15, 50, 800))
    with pytest.raises(pkg.VerificationFailed, match="fixture residue is non-zero"):
        pkg.verify_cleanup(conn_dirty, manifest_path=manifest)


def test_cli_subprocess_isolated_mode_loads_fixture_module(tmp_path: Path):
    """Running `python -I scripts/platform/verify_m2_3c_dev_package.py` in a subprocess must load the fixture module."""
    exp = pkg.expected_definitions()
    driver_dir = tmp_path / "fake_driver"
    driver_dir.mkdir()
    (driver_dir / "psycopg2.py").write_text(
        f"""
BASE_CONSTRAINT = {exp["base_constraint"]!r}
BASE_PROSRC = {exp["base_prosrc"]!r}
EXPECTED_ARGS = {pkg.EXPECTED_RPC_ARGS!r}


class _Cursor:
    def __init__(self):
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def execute(self, query, params=None):
        q = " ".join(query.split())
        if "FROM pg_stat_activity" in q:
            self._rows = []
        elif "AS m1s2_ok" in q:
            self._rows = [(True, True, True, False)]
        elif "WHERE version = '20261021150000' OR name = 'ai_budget_failure_codes_m2_3c'" in q:
            self._rows = []
        elif "FROM pg_constraint c" in q:
            self._rows = [("c", True, BASE_CONSTRAINT)]
        elif "FROM pg_proc p" in q:
            self._rows = [(BASE_PROSRC, False, ['search_path=""'], "plpgsql", EXPECTED_ARGS, "text", True)]
        elif "has_function_privilege('public'" in q:
            self._rows = [(False, False, False, True)]
        elif "WHERE id = ANY(" in q:
            self._rows = [(0, 0, 0, 0, 0)]
        elif "select (select count(*) from v3.videos)" in q:
            self._rows = [(7, 14, 3, 7, 42)]
        else:
            self._rows = [(1,)]

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _Conn:
    autocommit = True

    def set_session(self, **kwargs):
        pass

    def cursor(self):
        return _Cursor()

    def close(self):
        pass


def connect(dsn, **kwargs):
    return _Conn()
""",
        encoding="utf-8",
    )

    manifest = tmp_path / "it-m23c-manifest.json"
    script_path = Path(pkg.__file__).resolve()
    local_dsn = "host=/tmp/deeplingo-m23a-pg.Ab12Cd/socket port=55433 dbname=postgres user=postgres"

    for mode in ("preflight", "reconcile", "verify-cleanup"):
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                str(script_path),
                "--target",
                "local",
                "--local-dsn",
                local_dsn,
                "--driver-path",
                str(driver_dir),
                "--mode",
                mode,
                "--manifest",
                str(manifest),
            ],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"mode={mode} failed: stdout={proc.stdout}\nstderr={proc.stderr}"
        payload = json.loads(proc.stdout)
        if mode == "verify-cleanup":
            assert payload["clean"] is True
            assert payload["supplementary_table_counts"]["videos"] == 7
        elif mode == "preflight":
            assert payload["overall"] == "BASE"
        elif mode == "reconcile":
            assert payload["decision"] == "SAFE_TO_RETRY_APPLY"

    # Also verify `post-apply` in `python -I` subprocess loads `verify_content_failure_pg_m2_3c`
    # and reaches `inspect_state` (returning rc=2 VERIFICATION_FAILED on BASE, never ModuleNotFoundError).
    proc_post = subprocess.run(
        [
            sys.executable,
            "-I",
            str(script_path),
            "--target",
            "local",
            "--local-dsn",
            local_dsn,
            "--driver-path",
            str(driver_dir),
            "--mode",
            "post-apply",
            "--manifest",
            str(manifest),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_post.returncode == 2
    assert "ModuleNotFoundError" not in proc_post.stderr
    assert "expected M23C_APPLIED, got BASE" in proc_post.stderr

