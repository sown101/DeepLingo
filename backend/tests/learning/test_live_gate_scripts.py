"""The live gate scripts never delete anything a run did not create (no database: fake stores)."""
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "learning"


def load(name: str):
    """Import a gate script; its dead-AI environment and path entry are undone right after."""
    environ, path = dict(os.environ), list(sys.path)
    try:
        sys.path.insert(0, str(SCRIPTS))
        spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        os.environ.clear()
        os.environ.update(environ)
        sys.path[:] = path


class RecordingDb:
    """Records every command a script sends; reads return nothing."""

    def __init__(self):
        self.commands: list[tuple] = []

    def table(self, name):
        db, command = self, {"table": name, "op": "select", "filters": []}

        class Query:
            def select(self, *_):
                return self

            def delete(self):
                command["op"] = "delete"
                return self

            def insert(self, row):
                command["op"] = "insert"
                return self

            def eq(self, key, value):
                command["filters"].append((key, value))
                return self

            def limit(self, *_):
                return self

            def execute(self):
                if command["op"] != "select":
                    db.commands.append((command["op"], name, tuple(command["filters"])))
                return SimpleNamespace(data=[])

        return Query()


def fake_run(*, preflight):
    return SimpleNamespace(state={"run_id": "r1", "project": "dev-ref"}, learner=uuid4(), db=RecordingDb(),
                           preflight=preflight, save_manifest=lambda: None)


def refuse():
    raise SystemExit("DEEPLINGO_IT_LEARNER_ID is not a clean test learner")


def test_a_refused_preflight_deletes_nothing():
    gate = load("gate_quick_review_next")
    run = fake_run(preflight=refuse)
    with pytest.raises(SystemExit):
        gate.execute(run, [str(uuid4())])
    assert run.db.commands == []
    assert "learner" not in run.state and "concepts" not in run.state


def test_after_a_passed_preflight_cleanup_removes_only_the_runs_rows_of_the_configured_learner():
    gate = load("gate_quick_review_next")
    concept = str(uuid4())
    run = fake_run(preflight=lambda: {"language_code": "en"})

    def stop(*_args, **_kwargs):
        raise RuntimeError("stopped after the preflight")

    run.rows = stop
    with pytest.raises(RuntimeError):
        gate.execute(run, [concept])
    learner = str(run.learner)
    deletes = [command for command in run.db.commands if command[0] == "delete"]
    assert deletes == [
        ("delete", "review_states", (("user_id", learner), ("concept_id", concept))),
        ("delete", "learner_quick_review_skips", (("user_id", learner), ("concept_id", concept))),
        ("delete", "saved_concepts", (("user_id", learner), ("note", "it-tg:r1"))),
    ]


def test_the_race_gate_cleanup_deletes_nothing_before_its_setup_ran():
    race = load("race_quick_review_skip")
    run = fake_run(preflight=refuse)
    race.Run.cleanup(run)
    assert run.db.commands == []
