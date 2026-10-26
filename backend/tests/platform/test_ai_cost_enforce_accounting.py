"""M2.3c accounting, offline, through the two-way evidence matrix. Each reproduction reported on the review of b8c208f has
its own test, and so do the missing and duplicate evidence cases, the token distinctions (missing against zero), the cost
recomputed from the token counts, and the exit codes through the CLI. Journal and ledger rows are synthetic; the real
clients and PostgreSQL are covered by the other suites."""
from uuid import uuid4

import pytest

from scripts.platform import ai_cost_enforce_accounting as acc

PRICE = "gemini-2026-10-20"
ATTEMPT_EVENTS = ("provider_attempt", "provider_answer", "rpc_settle_begin", "rpc_settle_ok")


class _Price:
    """Stands in for the app's ModelPrice: the same cost rule, at a fixed price."""

    def cost(self, prompt_tokens, output_tokens):
        return (prompt_tokens * 0.30 + output_tokens * 2.50) / 1_000_000


def _manifest(cases=("sufficient",), keys=None):
    keys = keys or {name: str(uuid4()) for name in cases}
    return {"cases": list(cases), "case_keys": keys, "price_version": PRICE}


def _case(case, key, *, scope=None, attempts=((360, 200, 0.00024),), end=True, drop=()):
    """One case's journal: for each attempt, the reserve, the attempt (carrying its call id), the answer, the settle.
    `drop` names event kinds to leave out, to build the missing-evidence cases."""
    scope = scope or str(uuid4())
    events, seq, ids = [], 0, []

    def add(event, **fields):
        nonlocal seq
        seq += 1
        if event not in drop:
            events.append({"event": event, "case": case, "key": key, "seq": seq, **fields})

    add("case_start", kind="region_preparation")
    for total, status, actual in attempts:
        cid = str(uuid4())
        ids.append(cid)
        prompt, output = 300, total - 300
        add("rpc_reserve_begin", rpc="reserve_ai_budget", p_id=cid, p_scope_id=scope, p_kind="region_preparation",
            p_provider="gemini", p_model="gemini-test", p_price_version=PRICE, p_amount_usd="0.0028", p_work_key=key)
        add("rpc_reserve_ok", rpc="reserve_ai_budget", id=cid, scope_id=scope, state="reserved", reserved_usd=0.0028)
        add("provider_attempt", url_host="x", call_id=cid)
        add("provider_answer", call_id=cid, status=status, usage={"prompt_tokens": prompt, "completion_tokens": output, "total_tokens": total})
        add("rpc_settle_begin", rpc="settle_ai_budget", p_id=cid,
            p_actual_usd=str(actual) if actual is not None else None, p_http_status=str(status),
            p_prompt_tokens=str(prompt), p_output_tokens=str(output), p_total_tokens=str(total))
        add("rpc_settle_ok", rpc="settle_ai_budget", id=cid, state="settled", actual_usd=actual)
    if end:
        add("case_end")
    return events, ids, scope


def _row(cid, key, scope, *, state="settled", actual=0.00024, total=360, prompt=300, output=60, **extra):
    charged = actual if state == "settled" and actual is not None else (0.0028 if state == "expired" else 0.0)
    row = {"id": cid, "work_key": key, "scope_id": scope, "kind": "region_preparation", "provider": "gemini",
           "model": "gemini-test", "price_version": PRICE, "state": state, "reserved_usd": 0.0028,
           "charged_usd": charged, "actual_usd": actual if state == "settled" else None, "late_actual_usd": None,
           "bound_violation": False, "settle_conflict": False, "prompt_tokens": prompt, "output_tokens": output,
           "total_tokens": total, "http_status": 200}
    row.update(extra)
    return row


def _run(manifest, events, rows, *, prices=None):
    return acc.account(manifest, events + [{"event": "run_end", "stopped_run": None, "seq": 10_000}], rows, prices=prices)


def _codes(report, cls):
    return [i["code"] for i in report["issues"] if i["class"] == cls]


# --- consistency -----------------------------------------------------------------------------------------------------

def test_a_consistent_run_is_completed_with_known_totals_and_each_call_correlated():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope)], prices={"gemini-test": _Price()})
    assert report["status"] == "completed" and report["exit_code"] == 0 and report["issues"] == []
    assert report["totals"]["actual_total_usd"] == pytest.approx(0.00024) and report["correlated_calls"] == 1


# --- reproduction 1: the ledger shows a settled call the journal never attempted or settled --------------------------

def test_a_settled_ledger_row_with_no_attempt_or_settle_is_definite_not_completed():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, drop=("provider_attempt", "provider_answer", "rpc_settle_begin", "rpc_settle_ok"))
    report = _run(m, events, [_row(cid, key, scope)])
    assert report["status"] == "failed" and report["exit_code"] == 5
    assert "settled_without_settle" in _codes(report, "definite") and "settled_without_attempt" in _codes(report, "definite")


# --- reproduction 2: the journal acknowledged a settle with a cost; the ledger says released with zero charge -----------

def test_a_journal_settle_against_a_ledger_release_is_a_state_mismatch_and_fails():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope, state="released", actual=None, total=None, prompt=None, output=None,
                                   http_status=None)])
    assert report["status"] == "failed"
    assert "state_mismatch" in _codes(report, "definite")


def test_a_released_call_with_the_release_acknowledged_and_no_attempt_is_a_confirmed_zero():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    scope, cid = str(uuid4()), str(uuid4())
    events = [{"event": "case_start", "case": "sufficient", "key": key, "seq": 1},
              {"event": "rpc_reserve_begin", "case": "sufficient", "key": key, "rpc": "reserve_ai_budget", "p_id": cid,
               "p_scope_id": scope, "p_kind": "region_preparation", "p_provider": "gemini", "p_model": "gemini-test",
               "p_price_version": PRICE, "p_amount_usd": "0.0028", "p_work_key": key, "seq": 2},
              {"event": "rpc_reserve_ok", "case": "sufficient", "key": key, "id": cid, "scope_id": scope, "seq": 3},
              {"event": "rpc_release_begin", "case": "sufficient", "key": key, "p_id": cid, "seq": 4},
              {"event": "rpc_release_ok", "case": "sufficient", "key": key, "id": cid, "state": "released", "seq": 5},
              {"event": "case_end", "case": "sufficient", "key": key, "seq": 6}]
    row = _row(cid, key, scope, state="released", actual=None, total=None, prompt=None, output=None, http_status=None)
    report = _run(m, events, [row])
    assert report["status"] == "completed" and report["totals"]["confirmed_zero_releases"] == 1
    assert report["totals"]["actual_total_usd"] == 0.0


def test_a_released_row_without_a_journaled_release_is_definite():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, drop=ATTEMPT_EVENTS)
    report = _run(m, events, [_row(cid, key, scope, state="released", actual=None, total=None, prompt=None, output=None,
                                   http_status=None)])
    assert "released_without_release" in _codes(report, "definite") and report["status"] == "failed"


# --- reproduction 3: the ledger's prompt and output counts are wrong; the total is right ------------------------------

def test_wrong_prompt_and_output_counts_with_the_right_total_are_definite():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope, prompt=100, output=260)])  # total 360 still
    assert report["status"] == "failed"
    assert "tokens_mismatch" in _codes(report, "definite")
    assert "total_inconsistent" not in _codes(report, "definite")  # 100 + 260 is 360: the sums agree, the parts do not


def test_the_wrong_total_is_definite_even_when_the_parts_match_the_journal():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope, total=999)])
    assert report["status"] == "failed"
    assert "tokens_mismatch" in _codes(report, "definite") and "total_inconsistent" in _codes(report, "definite")


# --- two answers, two mismatching calls: each named by its own id ---------------------------------------------------

def test_two_answers_with_two_mismatching_calls_are_two_definite_mismatches_each_named():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (a, b), scope = _case("sufficient", key, attempts=((360, 200, 0.00024), (360, 200, 0.00024)))
    report = _run(m, events, [_row(a, key, scope, total=359, output=59), _row(b, key, scope, total=361, output=61)])
    assert report["status"] == "failed" and report["exit_code"] == 5
    named = sorted({i["call_id"] for i in report["issues"] if i["code"] == "tokens_mismatch"})
    assert named == sorted([a, b])


# --- missing evidence in each direction ------------------------------------------------------------------------------

def test_an_attempt_with_no_settle_is_unclear_and_its_row_cost_stays_unknown_until_settled():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, drop=("rpc_settle_begin", "rpc_settle_ok"))
    report = _run(m, events, [_row(cid, key, scope, state="reserved", actual=None, total=None, prompt=None, output=None,
                                   http_status=None)])
    assert report["status"] == "needs_reconciliation"
    assert "attempt_not_settled" in _codes(report, "unclear") and "open_reservation" in _codes(report, "unclear")
    assert report["totals"]["actual_total_usd"] is None


def test_a_settle_with_no_attempt_under_its_call_id_is_definite():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, drop=("provider_attempt", "provider_answer"))
    report = _run(m, events, [_row(cid, key, scope)])
    assert "settle_without_attempt" in _codes(report, "definite") and report["status"] == "failed"


def test_an_attempt_journaled_without_its_call_id_is_unclear_not_guessed():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    for e in events:
        if e["event"] == "provider_attempt":
            e.pop("call_id")
    report = _run(m, events, [_row(cid, key, scope)])
    assert "attempt_without_call_id" in _codes(report, "unclear")
    assert "settled_without_attempt" in _codes(report, "definite")  # the spend has no recorded cause
    assert report["status"] == "failed"


def test_a_duplicate_settle_or_attempt_is_definite_evidence():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    doubled = events + [dict(e, seq=e["seq"] + 100) for e in events if e["event"] == "rpc_settle_begin"]
    assert "duplicate_evidence" in _codes(_run(m, doubled, [_row(cid, key, scope)]), "definite")
    twice = events + [dict(e, seq=e["seq"] + 200) for e in events if e["event"] == "provider_attempt"]
    assert "duplicate_attempt" in _codes(_run(m, twice, [_row(cid, key, scope)]), "definite")


def test_a_ledger_row_with_no_journaled_reserve_is_definite():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    stray = _row(str(uuid4()), key, scope)
    report = _run(m, events, [_row(cid, key, scope), stray])
    assert "unjournaled_row" in _codes(report, "definite") and report["status"] == "failed"


# --- tokens: missing is not zero --------------------------------------------------------------------------------------

def test_a_missing_usage_on_the_answer_against_a_zero_settle_is_a_mismatch_not_a_match():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, attempts=((300, 200, 0.0), ))
    for e in events:
        if e["event"] == "provider_answer":
            e["usage"] = {}
    for e in events:
        if e["event"] == "rpc_settle_begin":
            e["p_prompt_tokens"] = "0"
            e["p_output_tokens"] = "0"
            e["p_total_tokens"] = "0"
    report = _run(m, events, [_row(cid, key, scope, actual=0.0, total=0, prompt=0, output=0)])
    assert "answer_settle_mismatch" in _codes(report, "definite") and report["status"] == "failed"


def test_a_real_zero_usage_on_both_sides_is_a_match_and_missing_on_both_sides_is_unclear():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, attempts=((0, 200, 0.0),))
    for e in events:
        if e["event"] == "rpc_settle_begin":
            e.update(p_prompt_tokens="0", p_output_tokens="0", p_total_tokens="0")
    for e in events:
        if e["event"] == "provider_answer":
            e["usage"] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    report = _run(m, events, [_row(cid, key, scope, actual=0.0, total=0, prompt=0, output=0)])
    assert report["status"] == "completed"  # zero is a real count, and it matches

    events, (cid,), scope = _case("sufficient", key)
    for e in events:
        if e["event"] == "provider_answer":
            e["usage"] = {}
        if e["event"] == "rpc_settle_begin":
            e.update(p_prompt_tokens=None, p_output_tokens=None, p_total_tokens=None)
    report = _run(m, events, [_row(cid, key, scope, prompt=None, output=None, total=None)])
    assert "usage_missing" in _codes(report, "unclear") and report["status"] == "needs_reconciliation"


# --- the cost is recomputed from the call's own token counts ----------------------------------------------------------

def test_a_cost_that_does_not_match_its_own_tokens_at_the_recorded_price_is_definite():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, attempts=((360, 200, 0.0009),))  # 0.00024 is what 300/60 costs
    for e in events:
        if e["event"] == "rpc_settle_ok":
            e["actual_usd"] = 0.0009
    report = _run(m, events, [_row(cid, key, scope, actual=0.0009)], prices={"gemini-test": _Price()})
    assert "cost_mismatch" in _codes(report, "definite") and report["status"] == "failed"


def test_a_model_without_a_recorded_price_is_unclear_not_recomputed_silently():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope)], prices={})
    assert "price_unknown" in _codes(report, "unclear") and report["status"] == "needs_reconciliation"


# --- unknown costs stay unknown --------------------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["expired", "reserved"])
def test_an_unknown_cost_stays_null_and_needs_reconciliation_not_zero(state):
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, drop=ATTEMPT_EVENTS)
    report = _run(m, events, [_row(cid, key, scope, state=state, actual=None, total=None, prompt=None, output=None,
                                   http_status=None)])
    assert report["status"] == "needs_reconciliation" and report["exit_code"] == 3
    assert report["totals"]["actual_total_usd"] is None
    field = "open_reserved_usd" if state == "reserved" else "expired_unknown_usd"
    assert report["totals"][field] == pytest.approx(0.0028)


def test_an_overrun_fails_a_settle_conflict_needs_reconciliation_and_a_price_version_mismatch_fails():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    assert _run(m, events, [_row(cid, key, scope, bound_violation=True)])["status"] == "failed"
    assert _run(m, events, [_row(cid, key, scope, settle_conflict=True)])["status"] == "needs_reconciliation"
    assert _run(m, events, [_row(cid, key, scope, price_version="other")])["status"] == "failed"


# --- run level: not run, interrupted, missing evidence ---------------------------------------------------------------

def test_an_empty_journal_and_an_empty_ledger_is_not_run_not_completed():
    report = acc.account(_manifest(), [], [])
    assert report["status"] == "not_run" and report["exit_code"] == 3
    assert report["totals"]["calls"] == 0


def test_an_interrupted_case_and_a_run_without_its_end_are_interrupted():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key, end=False)
    report = acc.account(m, events, [_row(cid, key, scope)])
    assert report["status"] == "interrupted" and report["exit_code"] == 3
    assert "case_not_ended" in _codes(report, "unclear") and "run_not_ended" in _codes(report, "unclear")


def test_a_planned_case_absent_from_a_finished_run_is_missing_evidence():
    m = _manifest(cases=("sufficient", "insufficient"))
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope)])
    assert report["case_states"]["insufficient"] == "missing_evidence"
    assert report["status"] == "needs_reconciliation" and "case_missing" in _codes(report, "missing")


def test_a_ledger_row_under_an_unplanned_identity_is_never_called_completed():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    report = _run(m, events, [_row(cid, key, scope), _row(str(uuid4()), "stranger", scope)])
    assert report["status"] == "failed" and "unjournaled_row" in _codes(report, "definite")


# --- the exit codes through the CLI ----------------------------------------------------------------------------------

def _cli_run_dir(tmp_path, manifest, events, rows, monkeypatch):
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


def test_the_reconcile_command_exits_zero_only_when_completed_and_nonzero_otherwise(tmp_path, monkeypatch):
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    events = events + [{"event": "run_end", "stopped_run": None, "seq": 10_000}]
    priced = {**m, "prices": {"gemini-test": {"input_usd_per_million": 0.30, "output_usd_per_million": 2.50,
                                              "price_version": PRICE}}}  # the run saved the table it priced with
    cli, _ = _cli_run_dir(tmp_path, priced, events, [_row(cid, key, scope)], monkeypatch)
    assert _reconcile(cli, tmp_path) == 0

    events_bad, (b,), scope_b = _case("sufficient", key, drop=("provider_attempt", "provider_answer",
                                                              "rpc_settle_begin", "rpc_settle_ok"))
    cli, _ = _cli_run_dir(tmp_path, m, events_bad + [{"event": "run_end", "stopped_run": None, "seq": 10_000}],
                          [_row(b, key, scope_b)], monkeypatch)
    assert _reconcile(cli, tmp_path) == 5  # settled without evidence: failed, not a pass


def test_the_reconcile_command_reports_a_run_that_never_started_as_not_run(tmp_path, monkeypatch):
    cli, _ = _cli_run_dir(tmp_path, _manifest(), [], [], monkeypatch)
    assert _reconcile(cli, tmp_path) == 3


def test_cleanup_refuses_before_any_connection_when_the_run_is_not_reconciled(tmp_path, monkeypatch):
    from scripts.platform import smoke_ai_cost_enforce_run as cli

    cli_mod, run_dir = _cli_run_dir(tmp_path, _manifest(), [], [], monkeypatch)
    (run_dir / "accounting.json").unlink(missing_ok=True)
    opened = []
    monkeypatch.setattr(cli.cleanup_cli, "connect", lambda *a: opened.append(a))
    with pytest.raises(SystemExit, match="reconcile the run first"):
        cli.main(["cleanup", "--run-id", "m23c-acc-cli", "--out", str(tmp_path / "runs"), "--expected-host", "h",
                  "--project-ref", "ref"])
    assert opened == []


# --- identity at every boundary: journal to ledger, answer and error to attempt, case and key ------------------------

def _two_calls(case="sufficient", n=2):
    m = {**_manifest(), "prices": {"gemini-test": {"input_usd_per_million": 0.30, "output_usd_per_million": 2.50,
                                                   "price_version": PRICE}}}
    key = m["case_keys"][case]
    events, ids, scope = _case(case, key, attempts=tuple((360, 200, 0.00024) for _ in range(n)))
    return m, key, events, ids, scope


def test_a_full_journal_with_no_ledger_rows_is_failed_with_every_call_named_and_no_total():
    m, key, events, ids, scope = _two_calls()
    report = _run(m, events, [])
    assert report["status"] == "failed" and report["exit_code"] == 5
    named = sorted(i["call_id"] for i in report["issues"] if i["code"] == "missing_ledger_row")
    assert named == sorted(ids)
    assert report["totals"]["actual_total_usd"] is None  # not a complete total: the visible spend is not all of it


def test_one_ledger_row_of_two_leaves_the_other_call_named_and_the_total_unknown():
    m, key, events, ids, scope = _two_calls()
    report = _run(m, events, [_row(ids[0], key, scope, actual=0.00024, total=360, prompt=300, output=60)])
    assert report["status"] == "failed"
    assert [i["call_id"] for i in report["issues"] if i["code"] == "missing_ledger_row"] == [ids[1]]
    assert report["totals"]["actual_total_usd"] is None


def test_a_missing_row_in_the_middle_of_three_is_named_and_the_others_still_checked():
    m, key, events, ids, scope = _two_calls(n=3)
    rows = [_row(ids[0], key, scope, actual=0.00024), _row(ids[2], key, scope, actual=0.00024)]
    report = _run(m, events, rows)
    assert report["status"] == "failed"
    assert [i["call_id"] for i in report["issues"] if i["code"] == "missing_ledger_row"] == [ids[1]]


def test_an_answer_naming_another_call_leaves_its_attempt_unanswered_and_the_other_id_is_definite():
    m, key, events, ids, scope = _two_calls()
    answers = [e for e in events if e["event"] == "provider_answer"]
    answers[0]["call_id"] = str(uuid4())  # an id no attempt carries
    rows = [_row(ids[0], key, scope, actual=0.00024), _row(ids[1], key, scope, actual=0.00024)]
    report = _run(m, events, rows)
    assert report["status"] == "failed"
    assert "outcome_without_attempt" in _codes(report, "definite")
    assert "attempt_without_outcome" in _codes(report, "unclear")


def test_an_error_naming_another_call_is_treated_the_same_way():
    m, key, events, ids, scope = _two_calls()
    answers = [e for e in events if e["event"] == "provider_answer"]
    answers[0]["event"] = "provider_error"
    answers[0].pop("status")
    answers[0].pop("usage")
    answers[0]["call_id"] = ids[1]  # names the second attempt; the first attempt is left open
    rows = [_row(ids[0], key, scope, actual=0.00024), _row(ids[1], key, scope, actual=0.00024)]
    report = _run(m, events, rows)
    assert report["status"] == "failed"
    assert "outcome_identity_mismatch" not in _codes(report, "definite")  # the error matches the second attempt's own case
    assert [i["call_id"] for i in report["issues"] if i["code"] == "attempt_without_outcome"] == [ids[0]]


def test_an_answer_with_no_call_id_is_unclear_and_its_attempt_is_not_matched_by_position():
    m, key, events, ids, scope = _two_calls(n=1)
    for e in events:
        if e["event"] == "provider_answer":
            e.pop("call_id")
    report = _run(m, events, [_row(ids[0], key, scope, actual=0.00024)])
    assert "outcome_without_call_id" in _codes(report, "unclear")
    assert "attempt_without_outcome" in _codes(report, "unclear")
    assert report["status"] == "needs_reconciliation"


def test_an_outcome_from_another_case_with_the_same_call_id_is_an_identity_mismatch():
    m = _manifest(cases=("sufficient", "mid_run"))
    key_a, key_b = m["case_keys"]["sufficient"], m["case_keys"]["mid_run"]
    events_a, (cid,), scope = _case("sufficient", key_a)
    events_b, _, _ = _case("mid_run", key_b, attempts=())
    # a second case's answer carries the first case's call id
    answer = {"event": "provider_answer", "case": "mid_run", "key": key_b, "call_id": cid, "status": 200,
              "usage": {"prompt_tokens": 300, "completion_tokens": 60, "total_tokens": 360}, "seq": 500}
    report = _run(m, events_a + events_b + [answer], [_row(cid, key_a, scope, actual=0.00024)])
    assert "outcome_identity_mismatch" in _codes(report, "definite")
    assert report["status"] == "failed"


def test_a_duplicate_answer_for_one_attempt_is_definite():
    m, key, events, ids, scope = _two_calls(n=1)
    dup = dict(next(e for e in events if e["event"] == "provider_answer"), seq=900)
    report = _run(m, events + [dup], [_row(ids[0], key, scope, actual=0.00024)])
    assert "outcome_without_attempt" in _codes(report, "definite") and report["status"] == "failed"


def test_a_settle_identity_outside_its_attempts_case_is_a_definite_mismatch():
    m = _manifest(cases=("sufficient", "mid_run"))
    key_a, key_b = m["case_keys"]["sufficient"], m["case_keys"]["mid_run"]
    events_a, (cid,), scope = _case("sufficient", key_a)
    for e in events_a:
        if e["event"] == "rpc_settle_begin":
            e["case"] = "mid_run"
    events_b, _, _ = _case("mid_run", key_b, attempts=())
    report = _run(m, events_a + events_b, [_row(cid, key_a, scope, actual=0.00024)])
    assert "settle_identity_mismatch" in _codes(report, "definite") and report["status"] == "failed"


# --- through the CLI: the exit codes for each of these ----------------------------------------------------------------

@pytest.mark.parametrize("which", ["no_rows", "one_of_two", "wrong_answer_id", "clean"])
def test_the_cli_exit_code_follows_the_identity_outcome(tmp_path, monkeypatch, which):
    m, key, events, ids, scope = _two_calls()
    events = events + [{"event": "run_end", "stopped_run": None, "seq": 10_000}]
    rows = {
        "no_rows": [],
        "one_of_two": [_row(ids[0], key, scope, actual=0.00024)],
        "wrong_answer_id": None,
        "clean": [_row(ids[0], key, scope, actual=0.00024), _row(ids[1], key, scope, actual=0.00024)],
    }[which]
    if which == "wrong_answer_id":
        for e in events:
            if e["event"] == "provider_answer" and e["call_id"] == ids[0]:
                e["call_id"] = str(uuid4())
        rows = [_row(ids[0], key, scope, actual=0.00024), _row(ids[1], key, scope, actual=0.00024)]
    cli, _ = _cli_run_dir(tmp_path, m, events, rows, monkeypatch)
    code = _reconcile(cli, tmp_path)
    assert code == {"no_rows": 5, "one_of_two": 5, "wrong_answer_id": 5, "clean": 0}[which]
    if which != "clean":
        assert code != 0  # never a pass, never a total that hides the missing spend


# --- every boundary: missing, extra and wrong identity -----------------------------------------------------------------

def test_an_acknowledged_reserve_that_was_never_sent_is_definite():
    m, key, events, ids, scope = _two_calls(n=1)
    events = [e for e in events if not (e["event"] == "rpc_reserve_begin")]
    report = _run(m, events, [_row(ids[0], key, scope, actual=0.00024)])
    assert "reserve_ack_without_send" in _codes(report, "definite") and report["status"] == "failed"


def test_an_acknowledged_settle_that_was_never_sent_is_definite():
    m, key, events, ids, scope = _two_calls(n=1)
    events = [e for e in events if e["event"] not in ("rpc_settle_begin",)]
    report = _run(m, events, [_row(ids[0], key, scope, actual=0.00024)])
    assert "settle_ack_without_send" in _codes(report, "definite") and report["status"] == "failed"


def test_a_settle_acknowledgement_for_another_case_is_an_identity_mismatch():
    m = _manifest(cases=("sufficient", "mid_run"))
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    for e in events:
        if e["event"] == "rpc_settle_ok":
            e["case"] = "mid_run"
    report = _run(m, events, [_row(cid, key, scope, actual=0.00024)])
    assert "settle_identity_mismatch" in _codes(report, "definite") and report["status"] == "failed"


def test_an_event_for_a_case_that_never_started_is_definite():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    ghost = {"event": "provider_attempt", "case": "ghost", "key": str(uuid4()), "call_id": str(uuid4()), "seq": 999}
    report = _run(m, events + [ghost], [_row(cid, key, scope, actual=0.00024)])
    assert "event_without_case_start" in _codes(report, "definite") and report["status"] == "failed"


def test_an_event_carrying_another_key_than_its_case_is_definite():
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    for e in events:
        if e["event"] == "provider_answer":
            e["key"] = str(uuid4())
    report = _run(m, events, [_row(cid, key, scope, actual=0.00024)])
    assert "event_key_mismatch" in _codes(report, "definite") and report["status"] == "failed"


def test_the_cli_exits_nonzero_for_an_event_outside_any_started_case(tmp_path, monkeypatch):
    m = _manifest()
    key = m["case_keys"]["sufficient"]
    events, (cid,), scope = _case("sufficient", key)
    events = events + [{"event": "provider_attempt", "case": "ghost", "key": str(uuid4()), "call_id": str(uuid4()), "seq": 999},
                       {"event": "run_end", "stopped_run": None, "seq": 10_000}]
    cli, _ = _cli_run_dir(tmp_path, m, events, [_row(cid, key, scope, actual=0.00024)], monkeypatch)
    assert _reconcile(cli, tmp_path) == 5
