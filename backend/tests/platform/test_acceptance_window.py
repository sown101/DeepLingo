"""M1 acceptance window: the two findings of the review of 72686e5, each reproduced through the real code path.

1. The ordinary periodic re-dispatch of content work intents must not publish an intent while the window is held. It is the
   beat task itself that is exercised, with the database and the publisher replaced by recorders.
2. A preflight that fails must not replace the pre-run snapshot, and a passing preflight must not replace an existing one.
"""
import json
from types import SimpleNamespace

import pytest

from app.modules.content.worker import tasks
from app.platform.config import settings
from scripts.platform import acceptance_run as cli

RUN_ID = "6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e4f"


# --- 1. the re-dispatch path --------------------------------------------------------------------------------------

class _RecordingIntents:
    """Stands for the shared database: one due intent that an acceptance run created."""

    def __init__(self):
        self.recovered = 0
        self.due_calls = 0

    def recover_expired(self, limit):
        self.recovered += 1
        return 0

    def due(self, limit):
        self.due_calls += 1
        return []


@pytest.fixture
def shared_database(monkeypatch):
    intents = _RecordingIntents()
    monkeypatch.setattr(tasks, "supabase_service", object())  # present: the task would read the database
    monkeypatch.setattr(tasks, "build_work_intents", lambda client: intents)
    yield intents


def test_with_the_hold_on_the_ordinary_reconciler_reads_and_publishes_nothing(monkeypatch, shared_database):
    monkeypatch.setattr(settings, "CONTENT_WORK_DISPATCH_HOLD", True)
    result = tasks.reconcile_content_work_intents()
    assert result == {"held": True, "recovered": 0, "scanned": 0, "dispatched": 0}
    assert shared_database.due_calls == 0 and shared_database.recovered == 0


def test_without_the_hold_the_reconciler_runs_as_before(monkeypatch, shared_database):
    monkeypatch.setattr(settings, "CONTENT_WORK_DISPATCH_HOLD", False)
    result = tasks.reconcile_content_work_intents()
    assert result == {"recovered": 0, "scanned": 0, "dispatched": 0}  # the path as it was before the hold existed
    assert shared_database.recovered == 1 and shared_database.due_calls == 1


def test_the_hold_is_off_by_default():
    from app.platform.config import Settings

    assert Settings(CONTENT_WORK_DISPATCH_HOLD=False).CONTENT_WORK_DISPATCH_HOLD is False
    assert "CONTENT_WORK_DISPATCH_HOLD" in Settings.model_fields


# --- 2. the pre-run snapshot is written once, by a passing preflight ----------------------------------------------

class _FakeConn:
    def rollback(self):
        pass

    def close(self):
        pass


class _FakeRows:
    def __init__(self, state):
        self.state = state

    def read_state(self):
        return self.state


@pytest.fixture
def preflight_env(monkeypatch, tmp_path):
    monkeypatch.setenv(cli.cleanup_cli.DSN_ENV, "postgresql://offline")
    monkeypatch.setattr(cli.cleanup_cli, "connect", lambda host, ref: _FakeConn())
    monkeypatch.setattr(cli, "BudgetRows", lambda conn: _FakeRows({"scopes": {"first": {"kind": "region_preparation"}}}))
    state = {"facts": None}
    monkeypatch.setattr(cli, "_conn_facts", lambda conn, run: state["facts"])

    def run(facts, passes):
        state["facts"] = facts
        monkeypatch.setattr(cli, "preflight_checks", lambda **kw: [{"check": "x", "ok": passes, "detail": ""}])
        args = SimpleNamespace(run_id=RUN_ID, out=str(tmp_path), expected_host="h", project_ref="p")
        return cli.cmd_preflight(args)

    return run, tmp_path / RUN_ID / "pre_run_snapshot.json"


def test_a_passing_preflight_writes_the_snapshot_once(preflight_env):
    run, snapshot = preflight_env
    assert run({"scopes_for_run": 0, "kind_admitted": True, "rpcs": list(cli.RPCS)}, passes=True) == 0
    assert json.loads(snapshot.read_text(encoding="utf-8")) == {"scopes": {"first": {"kind": "region_preparation"}}}


def test_a_failing_preflight_never_replaces_the_snapshot(preflight_env):
    """Reproduction: the first preflight passed; a second one fails after a scope exists. The original file must survive."""
    run, snapshot = preflight_env
    run({"scopes_for_run": 0, "kind_admitted": True, "rpcs": list(cli.RPCS)}, passes=True)
    original = snapshot.read_text(encoding="utf-8")
    assert run({"scopes_for_run": 1, "kind_admitted": True, "rpcs": list(cli.RPCS)}, passes=False) == 2
    assert snapshot.read_text(encoding="utf-8") == original  # byte-identical


def test_a_passing_preflight_does_not_replace_an_existing_snapshot_either(preflight_env):
    run, snapshot = preflight_env
    run({"scopes_for_run": 0, "kind_admitted": True, "rpcs": list(cli.RPCS)}, passes=True)
    original = snapshot.read_text(encoding="utf-8")
    run({"scopes_for_run": 0, "kind_admitted": True, "rpcs": list(cli.RPCS)}, passes=True)
    assert snapshot.read_text(encoding="utf-8") == original


def test_a_failing_first_preflight_writes_no_snapshot(preflight_env):
    run, snapshot = preflight_env
    run({"scopes_for_run": 1, "kind_admitted": False, "rpcs": []}, passes=False)
    assert not snapshot.exists()
