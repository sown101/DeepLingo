"""M1 acceptance operator CLI, offline: the preflight checks over a configuration, the folders that must lie outside the
repository, and the cleanup gate's refusals before any connection. No database is touched."""
from types import SimpleNamespace

import pytest

from scripts.platform import acceptance_run as cli

REPO = cli.cleanup_cli.REPO_ROOT
RUN = "6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e4f"


def _settings(**overrides):
    values = dict(ACCEPTANCE_RUN_ID=RUN, ACCEPTANCE_ISOLATED=True, AI_COST_LEDGER_MODE="enforce", ACCEPTANCE_CAP_USD=0.33,
                  AI_PROVIDER="gemini", CONTENT_TRANSCRIPT_SOURCE="caption_track", COMPANION_REALTIME_ENABLED=False,
                  ACCEPTANCE_JOURNAL_PATH="C:/Users/Lenovo/deeplingo-evidence/run/journal.jsonl")
    values.update(overrides)
    return SimpleNamespace(**values)


def test_a_configuration_the_design_names_passes_every_offline_check(tmp_path):
    checks = cli.preflight_checks(settings=_settings(), run_dir=tmp_path / "run", repo_root=REPO, conn_facts=None)
    failed = [c["check"] for c in checks if not c["ok"]]
    assert failed == ["database facts read"]  # only the database part is not run without a DSN


@pytest.mark.parametrize("overrides, failing", [
    ({"ACCEPTANCE_RUN_ID": "nope"}, "run id is a UUID"),
    ({"ACCEPTANCE_ISOLATED": False}, "isolated runtime"),
    ({"AI_COST_LEDGER_MODE": "record"}, "ledger mode is enforce"),
    ({"ACCEPTANCE_CAP_USD": 0.9}, "cap within one run"),
    ({"AI_PROVIDER": "openai"}, "provider is gemini"),
    ({"CONTENT_TRANSCRIPT_SOURCE": "gemini_youtube"}, "transcript source is caption_track"),
    ({"COMPANION_REALTIME_ENABLED": True}, "realtime companion is off"),
    ({"ACCEPTANCE_JOURNAL_PATH": str(REPO / "journal.jsonl")}, "journal lives outside the repository"),
])
def test_each_departure_from_the_design_fails_its_check(tmp_path, overrides, failing):
    checks = cli.preflight_checks(settings=_settings(**overrides), run_dir=tmp_path / "run", repo_root=REPO, conn_facts=None)
    assert failing in {c["check"] for c in checks if not c["ok"]}


def test_the_database_checks_pass_only_when_every_fact_holds(tmp_path):
    facts = {"kind_admitted": True, "rpcs": list(cli.RPCS), "scopes_for_run": 0}
    checks = cli.preflight_checks(settings=_settings(), run_dir=tmp_path / "run", repo_root=REPO, conn_facts=facts)
    assert all(c["ok"] for c in checks)
    facts["kind_admitted"] = False
    checks = cli.preflight_checks(settings=_settings(), run_dir=tmp_path / "run", repo_root=REPO, conn_facts=facts)
    assert "scope kind acceptance_run is admitted" in {c["check"] for c in checks if not c["ok"]}


def test_a_run_folder_inside_the_repository_is_refused(tmp_path):
    checks = cli.preflight_checks(settings=_settings(), run_dir=REPO / "scratch" / "run", repo_root=REPO, conn_facts=None)
    assert "run folder lives outside the repository" in {c["check"] for c in checks if not c["ok"]}


def test_cleanup_refuses_without_accounting_before_any_connection(tmp_path):
    args = SimpleNamespace(run_id=RUN, out=str(tmp_path), expected_host="h", project_ref="p", accept_unclear=False)
    with pytest.raises(SystemExit, match="reconcile the run first"):
        cli.cmd_cleanup(args)


def test_cleanup_refuses_an_unclear_run_until_the_owner_accepts_it(tmp_path):
    run = tmp_path / RUN
    run.mkdir()
    (run / "accounting.json").write_text('{"status": "needs_reconciliation", "counts": {"definite": 0, "unclear": 2}}')
    args = SimpleNamespace(run_id=RUN, out=str(tmp_path), expected_host="h", project_ref="p", accept_unclear=False)
    with pytest.raises(SystemExit, match="accepts its unclear issues"):
        cli.cmd_cleanup(args)


def test_cleanup_refuses_a_run_with_definite_issues_even_when_accepted(tmp_path):
    run = tmp_path / RUN
    run.mkdir()
    (run / "accounting.json").write_text('{"status": "failed", "counts": {"definite": 1, "unclear": 0}}')
    args = SimpleNamespace(run_id=RUN, out=str(tmp_path), expected_host="h", project_ref="p", accept_unclear=True)
    with pytest.raises(SystemExit, match="definite issues"):
        cli.cmd_cleanup(args)


def test_the_journal_must_exist_to_be_reconciled(tmp_path):
    with pytest.raises(SystemExit, match="no journal"):
        cli.read_journal(tmp_path / "missing.jsonl")
