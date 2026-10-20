"""A25 race gate: "Bỏ mục này" racing an answer in Quick review, through the real API in-process.

Every case must end one way only: the question closed unanswered (no Attempt, FSRS card unchanged), or
answered once (one Attempt, the card moved once). Cases, on new cards (batch 1) and due cards (batch 2):

- forced skip first: the answer is held right after the Python execution check while the skip commits
  (the exact A25 window), then released; it must get 409 activity_closed;
- forced answer first: the skip arrives after the whole answer; the question stays answered;
- lost response: the answer is sent again with the same submission UUID and payload; the same Attempt
  comes back, a second assess is a reuse, and the card moves once;
- free race and staggered race: skip and answer start together, or the skip starts a little later.

It writes to a DEVELOPMENT database only and is never run by the normal test suite. Configuration comes
from the environment (the usual backend .env for SUPABASE_URL and the service key), plus:

  DEEPLINGO_IT_LEARNER_ID   a dedicated development learner with a language profile and no saved words,
                            review cards, Quick review skips, looked-up words or open Quick review batch
  DEEPLINGO_IT_PROJECT_REF  the Supabase project this run is authorized for; must match SUPABASE_URL
  DEEPLINGO_IT_CONCEPT_IDS  optional: comma-separated Concepts to save for the run (else picked from
                            Concepts with a dictionary gloss in the learner's language)

Test data is marked: saved words carry note `it-a25:<run id>`, and a manifest file lists the run's
sessions and Concepts. Cleanup removes only what the run created for that learner (its saved words,
skips, Quick review sessions and the review cards of its Concepts); shared content (Concepts,
dictionaries, examples, videos) is never deleted. No model is called: AI points at a dead local port.

Run from backend/:
  venv/Scripts/python scripts/learning/race_quick_review_skip.py
  venv/Scripts/python scripts/learning/race_quick_review_skip.py --cleanup it-a25-<run id>.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID, uuid4

# No model and no broker for this gate: a call to either fails at once instead of reaching a provider.
os.environ.update({"AI_BASE_URL": "http://127.0.0.1:9/v1", "AI_API_KEY": "it-no-network",
                   "GEMINI_API_KEY": "it-no-network", "REDIS_URL": "redis://127.0.0.1:9/0"})
sys.path.insert(0, os.getcwd())

P = "/api/v1/v3"
ME = {"Authorization": "Bearer it.a25.learner"}
OTHER = {"Authorization": "Bearer it.a25.stranger"}
RECOGNITION = "concept_to_meaning"
DELAYS = [0.05, 0.2, 0.5, 1.0]
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""), flush=True)


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"{name} is required (see the module docstring)")
    return value


class Run:
    def __init__(self, manifest: Path, learner: UUID):
        from fastapi.testclient import TestClient

        from app.bootstrap.wiring.clients import service_client
        from app.bootstrap.wiring.identity import get_jwt_verifier
        from app.main import app
        from app.modules.identity.domain.principal import CurrentUser

        stranger = uuid4()

        class Verifier:
            def verify(self, token: str) -> CurrentUser:
                return CurrentUser(id=stranger if token.endswith(".stranger") else learner)

        app.dependency_overrides[get_jwt_verifier] = lambda: Verifier()
        self.client = TestClient(app)
        self.db = service_client().schema("v3")
        self.learner = learner
        self.manifest = manifest
        self.state = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}

    def save_manifest(self) -> None:
        self.manifest.write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    # --- reads ------------------------------------------------------------------------------

    def rows(self, table: str, **eq) -> list[dict]:
        query = self.db.table(table).select("*")
        for key, value in eq.items():
            query = query.eq(key, str(value))
        return query.execute().data or []

    def card(self, concept_id: str) -> dict | None:
        found = self.rows("review_states", user_id=self.learner, concept_id=concept_id, review_mode=RECOGNITION)
        return found[0] if found else None

    def events(self, card: dict | None) -> int:
        return len(self.rows("review_events", review_state_id=card["id"])) if card else 0

    def snapshot(self, concept_id: str) -> dict | None:
        """The card and its event count before a case acts (a due card already has events)."""
        card = self.card(concept_id)
        return {**card, "_events": self.events(card)} if card else None

    def activity(self, activity_id: str) -> dict:
        return self.rows("session_activities", id=activity_id)[0]

    # --- API --------------------------------------------------------------------------------

    def submit(self, activity_id: str, option: int, submission_id: UUID):
        return self.client.post(f"{P}/learner/me/session-activities/{activity_id}/attempts", headers=ME,
                                json={"submission_id": str(submission_id), "raw_response": {"selected_option": option}})

    def answer(self, activity_id: str, option: int, submission_id: UUID | None = None):
        submitted = self.submit(activity_id, option, submission_id or uuid4())
        if submitted.status_code != 200:
            return submitted, None
        attempt_id = submitted.json()["attempt"]["attempt_id"]
        return submitted, self.client.post(f"{P}/learner/me/attempts/{attempt_id}/assess", headers=ME, json={})

    def skip(self, session_id: str, activity_id: str):
        return self.client.post(f"{P}/learner/me/quick-review/sessions/{session_id}/activities/{activity_id}/skip",
                                headers=ME, json={})

    # --- setup and cleanup -------------------------------------------------------------------

    def preflight(self) -> dict:
        profile = self.rows("user_language_preferences", user_id=self.learner, is_primary="true")
        check("learner has a language profile", bool(profile))
        busy = {table: len(self.rows(table, user_id=self.learner)) for table in (
            "saved_concepts", "review_states", "learner_quick_review_skips", "learner_looked_up_concepts")}
        open_batches = [row for row in self.rows("learning_sessions", user_id=self.learner)
                        if (row.get("goal") or {}).get("origin") == "quick_review" and row["status"] != "completed"]
        if any(busy.values()) or open_batches or not profile:
            sys.exit(f"DEEPLINGO_IT_LEARNER_ID is not a clean test learner: {busy}, open batches={len(open_batches)}")
        return profile[0]

    def pick_concepts(self, language: str) -> list[str]:
        chosen = os.environ.get("DEEPLINGO_IT_CONCEPT_IDS", "").strip()
        if chosen:
            return [str(UUID(item.strip())) for item in chosen.split(",") if item.strip()]
        rows = (self.db.table("concepts").select("id,metadata").eq("language_code", language)
                .in_("type", ["vocabulary", "expression"]).limit(200).execute().data or [])
        return [row["id"] for row in rows if (row.get("metadata") or {}).get("sense_gloss")][:8]

    def setup(self) -> None:
        profile = self.preflight()
        run_id = self.state["run_id"]
        concepts = self.pick_concepts(profile["language_code"])
        self.state.update(concepts=concepts, sessions=[], learner=str(self.learner))
        self.save_manifest()
        for concept_id in concepts:
            self.db.table("saved_concepts").insert({"user_id": str(self.learner), "concept_id": concept_id,
                                                    "note": f"it-a25:{run_id}"}).execute()
        preview = self.client.get(f"{P}/learner/me/quick-review", headers=ME).json()
        if preview.get("new_count", 0) < 3:
            sys.exit(f"too few buildable questions for this learner's languages: {preview}")

    def require_manifest_of(self, project: str) -> None:
        """Refuse, before any delete, a manifest written for another project or another learner."""
        if self.state.get("project") != project or self.state.get("learner") != str(self.learner):
            sys.exit(f"manifest {self.manifest} belongs to project={self.state.get('project')!r} "
                     f"learner={self.state.get('learner')!r}, not to the configured project and learner; nothing deleted")

    def cleanup(self) -> None:
        """Only this run's rows for the configured learner; never shared content."""
        if "learner" not in self.state:
            return  # stopped before setup wrote anything
        self.require_manifest_of(self.state.get("project", ""))
        learner, concepts = str(self.learner), self.state.get("concepts", [])
        for session_id in self.state.get("sessions", []):
            # Activities, Attempts, Assessments and applications go with the session (on delete cascade).
            self.db.table("learning_sessions").delete().eq("id", session_id).eq("user_id", learner).execute()
        for concept_id in concepts:
            # The run's cards: the learner had none before (preflight); events go with them.
            self.db.table("review_states").delete().eq("user_id", learner).eq("concept_id", concept_id).execute()
            self.db.table("learner_quick_review_skips").delete().eq("user_id", learner).eq("concept_id", concept_id).execute()
        self.db.table("saved_concepts").delete().eq("user_id", learner).eq("note", f"it-a25:{self.state['run_id']}").execute()
        print(f"cleaned up run {self.state['run_id']}", flush=True)


# --- the A25 window ------------------------------------------------------------------------------

FORCED: dict[str, object] = {}


def hold_after_execution_check() -> None:
    """Patch the attempt service so a chosen submit runs `between` right after its execution check."""
    from app.modules.assessment.application.attempts import ActivityAttemptService

    original = ActivityAttemptService.submit_attempt

    class Held:
        def __init__(self, inner, between):
            self.inner, self.between = inner, between

        def get_execution(self, user, activity_id):
            result = self.inner.get_execution(user, activity_id)
            self.between()
            return result

    def submit(self, current_user, session_activity_id, submission):
        between = FORCED.pop(str(session_activity_id), None)
        if between is None:
            return original(self, current_user, session_activity_id, submission)
        held = ActivityAttemptService(execution_service=Held(self.execution_service, between), attempts=self.attempts)
        return original(held, current_user, session_activity_id, submission)

    ActivityAttemptService.submit_attempt = submit


def race(*calls):
    """Start the calls at the same moment on separate threads (separate connections)."""
    barrier, out = threading.Barrier(len(calls)), [None] * len(calls)

    def go(index, call):
        barrier.wait()
        try:
            out[index] = call()
        except Exception as exc:  # noqa: BLE001
            out[index] = exc

    threads = [threading.Thread(target=go, args=(index, call)) for index, call in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return out


# --- cases ---------------------------------------------------------------------------------------

def verdict(run: Run, label: str, row: dict, before: dict | None, submit_r, assess_r, skip_r) -> str:
    after, card = run.activity(row["id"]), run.card(row["concept_id"])
    attempts = run.rows("attempts", activity_id=row["id"])
    before_v, after_v = (before or {}).get("version", 0), (card or {}).get("version", 0)
    events_moved = run.events(card) - (before or {}).get("_events", 0)
    code = lambda response: None if response is None else getattr(response, "status_code", repr(response))  # noqa: E731
    codes = (code(skip_r), code(submit_r), code(assess_r))
    detail = f"codes(skip,submit,assess)={codes} status={after['status']} attempts={len(attempts)} v{before_v}->v{after_v}"
    skipped = after["status"] == "skipped" and not attempts and after_v == before_v and events_moved == 0
    answered = (after["status"] == "active" and len(attempts) == 1 and after_v == before_v + 1
                and events_moved == 1 and getattr(assess_r, "status_code", 0) == 200)
    check(f"{label}: closed unanswered or answered once, never both", skipped != answered, detail)
    check(f"{label}: no 422/500/503", all(code in (200, 409, None) for code in codes), detail)
    if skip_r is not None:
        check(f"{label}: word left Quick review", bool(run.rows("learner_quick_review_skips", user_id=run.learner,
                                                                concept_id=row["concept_id"])), detail)
        check(f"{label}: skip reports what happened", skip_r.json().get("question_closed") is skipped, detail)
    if skipped:
        check(f"{label}: the losing answer is 409 activity_closed",
              getattr(submit_r, "status_code", 0) == 409 and "activity_closed" in submit_r.text, detail)
    return "skip" if skipped else "answer"


def forced_skip_first(run: Run, session_id: str, row: dict, label: str) -> None:
    before, box = run.snapshot(row["concept_id"]), {}
    FORCED[row["id"]] = lambda: box.setdefault("skip", run.skip(session_id, row["id"]))
    submit_r, assess_r = run.answer(row["id"], row["expected_response_payload"]["correct_option"])
    won = verdict(run, label, row, before, submit_r, assess_r, box.get("skip"))
    check(f"{label}: the skip committed inside the held window and won", "skip" in box and won == "skip")


def forced_answer_first(run: Run, session_id: str, row: dict, label: str) -> None:
    before = run.snapshot(row["concept_id"])
    submit_r, assess_r = run.answer(row["id"], row["expected_response_payload"]["correct_option"])
    skip_r = run.skip(session_id, row["id"])
    check(f"{label}: the answer won", verdict(run, label, row, before, submit_r, assess_r, skip_r) == "answer")


def lost_response(run: Run, session_id: str, row: dict, label: str) -> None:
    before, submission = run.snapshot(row["concept_id"]), uuid4()
    option = row["expected_response_payload"]["correct_option"]
    first = run.submit(row["id"], option, submission)  # its response is "lost": the client sends it again
    again = run.submit(row["id"], option, submission)
    same = (first.status_code == again.status_code == 200
            and first.json()["attempt"]["attempt_id"] == again.json()["attempt"]["attempt_id"])
    check(f"{label}: the same UUID and payload return the same Attempt", same, f"{first.status_code}/{again.status_code}")
    attempt_id = again.json()["attempt"]["attempt_id"] if again.status_code == 200 else None
    assess_r = run.client.post(f"{P}/learner/me/attempts/{attempt_id}/assess", headers=ME, json={})
    repeat = run.client.post(f"{P}/learner/me/attempts/{attempt_id}/assess", headers=ME, json={})
    check(f"{label}: a second assess is a reuse", repeat.status_code == 200, str(repeat.status_code))
    check(f"{label}: answered once", verdict(run, label, row, before, again, assess_r, None) == "answer")


def free_race(run: Run, session_id: str, row: dict, label: str, delay: float = 0.0) -> None:
    before = run.snapshot(row["concept_id"])
    option = row["expected_response_payload"]["correct_option"]
    skip_r, answered = race(lambda: (time.sleep(delay), run.skip(session_id, row["id"]))[1],
                            lambda: run.answer(row["id"], option))
    submit_r, assess_r = answered if isinstance(answered, tuple) else (answered, None)
    verdict(run, label, row, before, submit_r, assess_r, skip_r)


CASES = [("forced skip first", forced_skip_first), ("forced answer first", forced_answer_first),
         ("lost response", lost_response), ("free race", free_race)]


def run_batch(run: Run, batch: int, kind: str) -> None:
    start = run.client.post(f"{P}/learner/me/quick-review/sessions", headers=ME, json={})
    check(f"batch {batch} ({kind}) starts", start.status_code == 200 and start.json()["created"], start.text[:200])
    session_id = str(start.json()["session_id"])
    run.state["sessions"].append(session_id)
    run.save_manifest()
    rows = sorted(run.rows("session_activities", session_id=session_id), key=lambda row: row["position"])
    if batch > 1:
        # Words answered in batch 1 come back as due cards; words skipped there are still new.
        check(f"batch {batch}: due cards are review opportunities", any(row["review_state_id"] for row in rows),
              str(len(rows)))
    stranger = run.client.get(f"{P}/learner/me/quick-review/sessions/{session_id}/next", headers=OTHER)
    check(f"batch {batch}: another learner gets 404 from next", stranger.status_code == 404, str(stranger.status_code))
    for index, row in enumerate(rows):
        name, case = CASES[index % len(CASES)]
        label = f"batch {batch} {kind} #{index + 1} {name}"
        if case is free_race and index >= len(CASES):
            case(run, session_id, row, label + " (staggered)", DELAYS[index % len(DELAYS)])
        else:
            case(run, session_id, row, label)
    done = run.client.get(f"{P}/learner/me/quick-review/sessions/{session_id}/next", headers=ME).json()
    check(f"batch {batch} completes through Quick review's next", done.get("status") == "completed", json.dumps(done)[:160])


def next_batch_due(run: Run) -> None:
    """Skipped words come back (API) and the run's cards become due (test data of this run only)."""
    for concept_id in run.state["concepts"]:
        run.client.delete(f"{P}/learner/me/quick-review/skips/{concept_id}", headers=ME)
        card = run.card(concept_id)
        if card:
            run.db.table("review_states").update({"due_at": (datetime.now(UTC) - timedelta(days=1)).isoformat()}) \
                .eq("id", card["id"]).eq("user_id", str(run.learner)).execute()


def final_invariants(run: Run) -> None:
    for session_id in run.state["sessions"]:
        for row in run.rows("session_activities", session_id=session_id):
            if row["status"] == "skipped":
                check(f"skipped question {row['id'][:8]} holds no Attempt", not run.rows("attempts", activity_id=row["id"]))
    for concept_id in run.state["concepts"]:
        card = run.card(concept_id)
        if card:
            check(f"card {concept_id[:8]}: one FSRS move per applied answer", card["version"] == run.events(card),
                  f"v{card['version']} events={run.events(card)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Vietnamese text on a Windows console
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cleanup", metavar="MANIFEST", help="only remove the data of an earlier run")
    parser.add_argument("--keep", action="store_true", help="leave the run's data in place for inspection")
    args = parser.parse_args()

    learner = UUID(require_env("DEEPLINGO_IT_LEARNER_ID"))
    project = require_env("DEEPLINGO_IT_PROJECT_REF")
    from app.platform.config import settings
    if settings.ENVIRONMENT in {"staging", "production"}:
        sys.exit(f"refusing to run with ENVIRONMENT={settings.ENVIRONMENT}")
    if (urlparse(settings.SUPABASE_URL).hostname or "").split(".")[0] != project:
        sys.exit("SUPABASE_URL does not point at DEEPLINGO_IT_PROJECT_REF")

    if args.cleanup:
        run = Run(Path(args.cleanup), learner)
        run.require_manifest_of(project)
        run.cleanup()
        return
    run_id = datetime.now(UTC).strftime("%Y%m%d%H%M%S") + "-" + uuid4().hex[:6]
    run = Run(Path(f"it-a25-{run_id}.json"), learner)
    run.state = {"run_id": run_id, "project": project}
    run.save_manifest()
    hold_after_execution_check()
    try:
        run.setup()
        run_batch(run, 1, "new cards")
        next_batch_due(run)
        run_batch(run, 2, "due and new cards")
        final_invariants(run)
    finally:
        if not args.keep:
            run.cleanup()
    failed = [(name, detail) for name, ok, detail in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed (manifest {run.manifest})")
    for name, detail in failed:
        print("FAILED:", name, detail[:300])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
