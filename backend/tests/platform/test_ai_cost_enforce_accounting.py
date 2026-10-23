"""M2.3c accounting, offline: each reproduction reported on the review of e791fb2 gets its own class, status and exit code;
unknown costs stay null; the statuses distinguish not run, interrupted, missing evidence and completed. The journal and
the ledger rows are synthetic here; the CLI and the PostgreSQL rows are covered by the other suites."""
from uuid import uuid4

import pytest

from scripts.platform import ai_cost_enforce_accounting as acc

PRICE = "gemini-2026-10-20"


def _manifest(cases=("sufficient",), keys=None):
    keys = keys or {name: str(uuid4()) for name in cases}
    return {"cases": list(cases), "case_keys": keys, "price_version": PRICE}


def _case(case, key, *, scope=None, attempts=((360, 200, 0.0006),), end=True):
    """One case's journal, as the run writes it: reserve, attempt, answer, settle, for each attempt."""
    scope = scope or str(uuid4())
    events, seq, ids = [], 0, []

    def add(event, **fields):
        nonlocal seq
        seq += 1
        events.append({"event": event, "case": case, "key": key, "seq": seq, **fields})

    add("case_start", kind="region_preparation")
    for total, status, actual in attempts:
        cid = str(uuid4())
        ids.append(cid)
        add("rpc_reserve_begin", rpc="reserve_ai_budget", p_id=cid, p_scope_id=scope, p_kind="region_preparation",
            p_provider="gemini", p_model="gemini-test", p_price_version=PRICE, p_amount_usd="0.0028", p_work_key=key)
        add("rpc_reserve_ok", rpc="reserve_ai_budget", id=cid, scope_id=scope, state="reserved", reserved_usd=0.0028)
        add("provider_attempt", url_host="x")
        add("provider_answer", status=status, usage={"total_tokens": total})
        add("rpc_settle_begin", rpc="settle_ai_budget", p_id=cid,
            p_actual_usd=str(actual) if actual is not None else None, p_http_status=str(status), p_total_tokens=str(total))
        add("rpc_settle_ok", rpc="settle_ai_budget", id=cid, state="settled", actual_usd=actual)
    if end:
        add("case_end")
    return events, ids, scope


def _row(cid, key, scope, *, state="settled", actual=0.0006, total=360, **extra):
    charged = actual if state == "settled" and actual is not None else (0.0028 if state == "expired" else 0.0)
    row = {"id": cid, "work_key": key, "scope_id": scope, "kind": "region_preparation", "provider": "gemini",
           "model": "gemini-test", "price_version": PRICE, "state": state, "reserved_usd": 0.0028,
           "charged_usd": charged, "actual_usd": actual if state == "settled" else None, "late_actual_usd": None,
           "bound_violation": False, "settle_conflict": False, "total_tokens": total, "http_status": 200}
    row.update(extra)
    return row


def _run(manifest, events, rows):
    return acc.account(manifest, events + [{"event": "run_end", "stopped_run": None, "seq": 10_000}], rows)


def _codes(report, cls):
    return [i["code"] for i in report["issues"] if i["class"] == cls]


def test_a_consistent_run_is_completed_with_known_totals():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope)])
    assert report["status"] == "completed" and report["exit_code"] == 0 and report["issues"] == []
    assert report["totals"]["actual_total_usd"] == pytest.approx(0.0006)


# Reproduction 1: 360 tokens in the journal, 999 in the ledger; a valid row beside it does not hide it.
def test_a_token_mismatch_is_definite_and_fails_even_with_a_valid_row_beside_it():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope, total=999)])
    assert report["status"] == "failed" and report["exit_code"] == 5
    assert "token_mismatch" in _codes(report, "definite")
    extra = _row(str(uuid4()), key, scope)  # a second row under the run's scope that the journal never recorded
    report = _run(m, events, [_row(cid, key, scope), extra])
    assert report["status"] == "failed" and "unjournaled_row" in _codes(report, "definite")


# Reproduction 2: expired or reserved with an unknown cost: the total stays null, and the run needs reconciliation.
@pytest.mark.parametrize("state", ["expired", "reserved"])
def test_an_unknown_cost_stays_null_and_needs_reconciliation_not_zero(state):
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope, state=state, actual=None, total=None)])
    assert report["status"] == "needs_reconciliation" and report["exit_code"] == 3
    assert report["totals"]["actual_total_usd"] is None
    field = "open_reserved_usd" if state == "reserved" else "expired_unknown_usd"
    assert report["totals"][field] == pytest.approx(0.0028)


def test_a_released_call_with_zero_charge_is_a_confirmed_zero_and_not_an_unknown():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    scope, cid = str(uuid4()), str(uuid4())
    events = [{"event": "case_start", "case": "sufficient", "key": key, "seq": 1},
              {"event": "rpc_reserve_begin", "case": "sufficient", "key": key, "rpc": "reserve_ai_budget", "p_id": cid,
               "p_scope_id": scope, "p_kind": "region_preparation", "p_provider": "gemini", "p_model": "gemini-test",
               "p_price_version": PRICE, "p_amount_usd": "0.0028", "p_work_key": key, "seq": 2},
              {"event": "rpc_reserve_ok", "case": "sufficient", "key": key, "id": cid, "scope_id": scope, "seq": 3},
              {"event": "case_end", "case": "sufficient", "key": key, "seq": 4}]
    report = _run(m, events, [_row(cid, key, scope, state="released", actual=None, total=None)])
    assert report["status"] == "completed"
    assert report["totals"]["confirmed_zero_releases"] == 1 and report["totals"]["actual_total_usd"] == 0.0


def test_a_released_call_that_carries_a_charge_is_definite():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope, state="released", actual=None, total=None, charged_usd=0.001)])
    assert "released_with_charge" in _codes(report, "definite") and report["status"] == "failed"


# Reproduction 3: nothing journaled and nothing in the ledger is not a completed run with a total of zero.
def test_an_empty_journal_and_an_empty_ledger_is_not_run_not_completed():
    report = acc.account(_manifest(), [], [])
    assert report["status"] == "not_run" and report["exit_code"] == 3
    assert report["totals"]["calls"] == 0 and report["totals"]["actual_total_usd"] == 0.0


def test_a_planned_case_absent_from_a_finished_run_is_missing_evidence():
    m = _manifest(cases=("sufficient", "insufficient"))
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope)])
    assert report["case_states"]["insufficient"] == "missing_evidence"
    assert report["status"] == "needs_reconciliation" and "case_missing" in _codes(report, "missing")


# Reproduction 4: two answers of 360 tokens, two calls of 359 and 361: each call disagrees with its own settle.
def test_two_answers_with_two_mismatching_calls_are_two_definite_token_mismatches_each_named():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (a, b), scope = _case("sufficient", key, attempts=((360, 200, 0.0006), (360, 200, 0.0006)))
    report = _run(m, events, [_row(a, key, scope, total=359), _row(b, key, scope, total=361)])
    assert report["status"] == "failed" and report["exit_code"] == 5
    named = [i["call_id"] for i in report["issues"] if i["code"] == "token_mismatch"]
    assert sorted(named) == sorted([a, b])


def test_an_attempt_with_no_settle_and_a_settle_with_no_attempt_are_both_reported():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    no_settle = [e for e in events if e["event"] not in ("rpc_settle_begin", "rpc_settle_ok")]
    report = _run(m, no_settle, [_row(cid, key, scope, state="reserved", actual=None, total=None)])
    assert "attempt_not_settled" in _codes(report, "unclear") and report["status"] == "needs_reconciliation"
    stray = [e for e in events if e["event"] not in ("provider_attempt", "provider_answer")]
    report = _run(m, stray, [_row(cid, key, scope)])
    assert "settle_without_attempt" in _codes(report, "definite") and report["status"] == "failed"


def test_an_overrun_fails_a_settle_conflict_needs_reconciliation_and_a_price_mismatch_fails():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    assert _run(m, events, [_row(cid, key, scope, bound_violation=True)])["status"] == "failed"
    assert _run(m, events, [_row(cid, key, scope, settle_conflict=True)])["status"] == "needs_reconciliation"
    assert _run(m, events, [_row(cid, key, scope, price_version="other")])["status"] == "failed"


def test_an_interrupted_case_and_a_run_without_its_end_are_interrupted():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, end=False)
    report = acc.account(m, events, [_row(cid, key, scope)])  # no run_end either
    assert report["status"] == "interrupted" and report["exit_code"] == 3
    assert "case_not_ended" in _codes(report, "unclear") and "run_not_ended" in _codes(report, "unclear")


def test_a_settle_outcome_not_journaled_is_unclear_and_the_row_still_supplies_its_known_cost():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    events = [e for e in events if e["event"] != "rpc_settle_ok"]
    report = _run(m, events, [_row(cid, key, scope)])
    assert "settle_outcome_unknown" in _codes(report, "unclear") and report["status"] == "needs_reconciliation"
    assert report["totals"]["actual_total_usd"] == pytest.approx(0.0006)


# --- through the CLI: exit codes, and cleanup refuses without reconciled accounting -------------------------------

def _run_dir_with(tmp_path, manifest, events, rows, monkeypatch):
    import json

    from scripts.platform import smoke_ai_cost_enforce_run as cli

    run_dir = tmp_path / "runs" / "m23c-acc-cli"
    run_dir.mkdir(parents=True, exist_ok=True)
    journal = run_dir / "journal.jsonl"
    journal.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    manifest = {**manifest, "run_id": "m23c-acc-cli", "journal": str(journal), "snapshot": str(run_dir / "s.json"),
                "plan": str(run_dir / "plan.json"), "verdict": None}
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    class _Conn:
        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(cli.cleanup_cli, "connect", lambda host, ref: _Conn())
    monkeypatch.setattr(cli, "fetch_call_rows", lambda conn, keys, scopes: rows)
    return cli, run_dir


def _reconcile(cli, tmp_path):
    return cli.main(["reconcile", "--run-id", "m23c-acc-cli", "--out", str(tmp_path / "runs"),
                     "--expected-host", "h", "--project-ref", "ref"])


def test_the_reconcile_command_exits_nonzero_until_the_run_is_completed(tmp_path, monkeypatch):
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    events = events + [{"event": "run_end", "stopped_run": None, "seq": 10_000}]
    cli, _ = _run_dir_with(tmp_path, m, events, [_row(cid, key, scope)], monkeypatch)
    assert _reconcile(cli, tmp_path) == 0  # completed

    events_bad, (b,), scope_b = _case("sufficient", key)
    cli, _ = _run_dir_with(tmp_path, m, events_bad + [{"event": "run_end", "stopped_run": None, "seq": 10_000}],
                           [_row(b, key, scope_b, total=999)], monkeypatch)
    assert _reconcile(cli, tmp_path) == 5  # a definite mismatch: failed


def test_the_reconcile_command_reports_a_run_that_never_started_as_not_run_not_completed(tmp_path, monkeypatch):
    cli, _ = _run_dir_with(tmp_path, _manifest(), [], [], monkeypatch)
    assert _reconcile(cli, tmp_path) == 3  # not run: nonzero, never a pass


def test_cleanup_refuses_before_any_connection_when_the_run_is_not_reconciled(tmp_path, monkeypatch):
    from scripts.platform import smoke_ai_cost_enforce_run as cli

    m = _manifest()
    cli_mod, run_dir = _run_dir_with(tmp_path, m, [], [], monkeypatch)
    (run_dir / "accounting.json").unlink(missing_ok=True)
    opened = []
    monkeypatch.setattr(cli.cleanup_cli, "connect", lambda *a: opened.append(a))
    with pytest.raises(SystemExit, match="reconcile the run first"):
        cli.main(["cleanup", "--run-id", "m23c-acc-cli", "--out", str(tmp_path / "runs"), "--expected-host", "h",
                  "--project-ref", "ref"])
    assert opened == []  # no connection, nothing deleted
