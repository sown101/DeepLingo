"""M1 lean-pass live gate: Quick review's own next end to end, batched content reads and latency.

DEVELOPMENT database only; never run by the normal test suite. Checks, on two batches (new cards, then
the same words due): next serves the stored questions in order without the answer key, completes the
batch and stores it completed; the practice /video-learning-sessions/{id}/next refuses the batch;
another learner gets 404; start resumes the open batch; each due card moves once; other-mode cards are
neither served nor moved; no ConceptMastery row appears. It also compares the batched content reads
(learning objects by video AND Concept, segments by ids, transcripts by video ids, due cards filtered by
review mode) with the one-by-one reads they replace, and prints p50/p95 latency of start, next, submit
and assess.

Configuration (plus the usual backend .env), as for race_quick_review_skip.py:

  DEEPLINGO_IT_LEARNER_ID       a clean development learner (see that script) whose Library holds
                                videos with occurrences of the Concepts below
  DEEPLINGO_IT_PROJECT_REF      the Supabase project this run is authorized for; must match SUPABASE_URL
  DEEPLINGO_IT_CONCEPT_IDS      comma-separated Concepts (at least 10) that occur in those videos
  DEEPLINGO_IT_MANIFEST_DIR     optional folder for the run manifest (default: the current folder)

Test data: saved words noted `it-tg:<run>`, other-mode review cards of other Concepts, the run's
sessions; all listed in the manifest and removed at the end (rows of the configured learner only; no
shared content). No model is called (AI points at a dead local port).

Run from backend/:
  venv/Scripts/python scripts/learning/gate_quick_review_next.py
  venv/Scripts/python scripts/learning/gate_quick_review_next.py --cleanup it-tg-<run id>.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID, uuid4

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import race_quick_review_skip as base  # noqa: E402  (sets the dead AI/Redis env first)

from race_quick_review_skip import ME, OTHER, P, RECOGNITION, check, results  # noqa: E402

OTHER_MODE = "meaning_to_concept"
OTHER_MODE_CARDS = 61  # more than the 60 due candidates read, so an unfiltered read would be crowded out
lat: dict[str, list[float]] = {}


def timed(name: str, call):
    start = time.perf_counter()
    response = call()
    lat.setdefault(name, []).append((time.perf_counter() - start) * 1000)
    return response


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cleanup", metavar="MANIFEST", help="only remove the data of an earlier run")
    args = parser.parse_args()
    learner = UUID(base.require_env("DEEPLINGO_IT_LEARNER_ID"))
    project = base.require_env("DEEPLINGO_IT_PROJECT_REF")
    from app.platform.config import settings
    if settings.ENVIRONMENT in {"staging", "production"}:
        sys.exit(f"refusing to run with ENVIRONMENT={settings.ENVIRONMENT}")
    if (urlparse(settings.SUPABASE_URL).hostname or "").split(".")[0] != project:
        sys.exit("SUPABASE_URL does not point at DEEPLINGO_IT_PROJECT_REF")
    if args.cleanup:
        run = base.Run(Path(args.cleanup), learner)
        run.require_manifest_of(project)
        cleanup(run)
        return
    concepts = [str(UUID(item)) for item in base.require_env("DEEPLINGO_IT_CONCEPT_IDS").split(",")]

    run_id = datetime.now(UTC).strftime("%Y%m%d%H%M%S") + "-" + uuid4().hex[:6]
    manifest = Path(os.environ.get("DEEPLINGO_IT_MANIFEST_DIR", ".")) / f"it-tg-{run_id}.json"
    run = base.Run(manifest, learner)
    run.state = {"run_id": run_id, "project": project}
    run.save_manifest()
    execute(run, concepts)
    failed = [(name, detail) for name, ok, detail in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed (manifest {manifest})")
    for name, values in lat.items():
        print(f"latency {name}: n={len(values)} p50={pct(values, .5):.0f}ms p95={pct(values, .95):.0f}ms "
              f"min={min(values):.0f} max={max(values):.0f}")
    for name, detail in failed:
        print("FAILED:", name, detail[:300])
    sys.exit(1 if failed else 0)


def execute(run: base.Run, concepts: list[str]) -> None:
    """The gate, then its cleanup. Until the preflight passes the manifest names no learner and no Concept,
    so a refused run (a learner with data of their own) deletes nothing."""
    try:
        gate(run, concepts)
    finally:
        cleanup(run)


def cleanup(run: base.Run) -> None:
    """Only this run's rows for the configured learner (the manifest was checked to be theirs)."""
    if "learner" not in run.state:
        return  # the preflight did not pass: nothing of this run exists
    learner, db = str(run.learner), run.db
    for session_id in run.state["sessions"]:
        db.table("learning_sessions").delete().eq("id", session_id).eq("user_id", learner).execute()
    for concept_id in run.state["concepts"] + run.state["other_mode_concepts"]:
        db.table("review_states").delete().eq("user_id", learner).eq("concept_id", concept_id).execute()
        db.table("learner_quick_review_skips").delete().eq("user_id", learner).eq("concept_id", concept_id).execute()
    db.table("saved_concepts").delete().eq("user_id", learner).eq("note", f"it-tg:{run.state['run_id']}").execute()
    print(f"cleaned up run {run.state['run_id']}", flush=True)


def repositories():
    from app.bootstrap.wiring.clients import service_client
    from app.modules.content.infrastructure.repositories.learning_objects import LearningObjectRepository
    from app.modules.content.infrastructure.repositories.transcript_segments import TranscriptSegmentRepository
    from app.modules.content.infrastructure.repositories.video_transcripts import VideoTranscriptRepository
    from app.modules.review.infrastructure.review_states import ReviewStateRepository
    client = service_client()
    return (LearningObjectRepository(client), TranscriptSegmentRepository(client), VideoTranscriptRepository(client),
            ReviewStateRepository(client))


def batched_reads(run: base.Run, concepts: list[str]) -> None:
    """The batched reads against the one-by-one reads they replace, on real PostgREST."""
    objects, segments, transcripts, _ = repositories()
    videos = [UUID(row["video_id"]) for row in run.rows("learner_videos", user_id=run.learner)]
    wanted = {UUID(item) for item in concepts}
    batched = objects.list_for_videos_concepts(videos, list(wanted))
    one_by_one = [row for video in videos for row in objects.list_for_video(video) if row.concept_id in wanted]
    every = [row for video in videos for row in objects.list_for_video(video)]
    check("learning_objects by video_ids AND concept_ids = per-video reads filtered to the Concepts",
          {row.id for row in batched} == {row.id for row in one_by_one} and batched,
          f"batched={len(batched)} one_by_one={len(one_by_one)}")
    check("learning_objects batch holds only the asked videos and Concepts (other Concepts in those videos left out)",
          all(row.video_id in videos and row.concept_id in wanted for row in batched) and len(every) > len(batched),
          f"all_in_videos={len(every)}")
    segment_ids = list({row.transcript_segment_id for row in batched})
    by_ids = segments.list_by_ids(segment_ids)
    check("transcript_segments by ids = get_by_id each",
          {(s.id, s.text) for s in by_ids} == {(s.id, s.text) for s in (segments.get_by_id(i) for i in segment_ids) if s},
          f"{len(by_ids)}/{len(segment_ids)}")
    check("transcript_segments by ids: an unknown id adds nothing", len(segments.list_by_ids(segment_ids + [uuid4()])) == len(by_ids))
    tracks = transcripts.list_for_videos(videos)
    check("video_transcripts by video ids = per-video reads",
          {t.id for t in tracks} == {t.id for video in videos for t in transcripts.list_for_video(video)} and tracks,
          str(len(tracks)))


def due_reads(run: base.Run, expected_due: set[str]) -> None:
    *_, states = repositories()
    from app.modules.review.domain.models import ReviewMode
    now = datetime.now(UTC)
    filtered = states.list_due_for_user(user_id=run.learner, due_at=now, limit=60, review_mode=ReviewMode.CONCEPT_TO_MEANING)
    unfiltered = states.list_due_for_user(user_id=run.learner, due_at=now, limit=60)
    check("due cards filtered by review_mode in the query: only concept_to_meaning, all of them",
          {str(row.concept_id) for row in filtered} == expected_due
          and all(row.review_mode == ReviewMode.CONCEPT_TO_MEANING for row in filtered),
          f"filtered={len(filtered)} expected={len(expected_due)}")
    check("without the filter the older other-mode cards fill the 60 slots (what the filter prevents)",
          len(unfiltered) == 60 and not ({str(row.concept_id) for row in unfiltered} & expected_due),
          f"unfiltered={len(unfiltered)}")


def run_batch(run: base.Run, label: str, *, expect_due: int, library_items: set[str],
              other_mode: set[str]) -> list[dict]:
    start = timed("start (build)", lambda: run.client.post(f"{P}/learner/me/quick-review/sessions", headers=ME, json={}))
    body = start.json()
    check(f"{label}: starts a new batch", start.status_code == 200 and body.get("created") is True, start.text[:200])
    session_id = str(body["session_id"])
    run.state["sessions"].append(session_id)
    run.save_manifest()
    for _ in range(3):
        again = timed("start (resume)", lambda: run.client.post(f"{P}/learner/me/quick-review/sessions", headers=ME, json={}))
        check(f"{label}: start again resumes the same batch",
              again.status_code == 200 and again.json()["created"] is False and str(again.json()["session_id"]) == session_id)
    rows = sorted(run.rows("session_activities", session_id=session_id), key=lambda row: row["position"])
    check(f"{label}: 10 questions (default batch)", len(rows) == 10 == body["activity_count"], str(len(rows)))
    due = [row for row in rows if row.get("review_state_id")]
    check(f"{label}: {expect_due} due cards", len(due) == expect_due, str(len(due)))
    check(f"{label}: no other-mode card served", not ({row["concept_id"] for row in rows} & other_mode))
    old = run.client.get(f"{P}/learner/me/video-learning-sessions/{session_id}/next", headers=ME)
    check(f"{label}: old /video-learning-sessions/{{id}}/next is 404 for this batch", old.status_code == 404,
          f"{old.status_code} {old.text[:120]}")
    stranger = run.client.get(f"{P}/learner/me/quick-review/sessions/{session_id}/next", headers=OTHER)
    check(f"{label}: another learner gets 404", stranger.status_code == 404, str(stranger.status_code))
    served: list[str] = []
    for step in range(len(rows) + 1):
        nxt = timed("next", lambda: run.client.get(f"{P}/learner/me/quick-review/sessions/{session_id}/next", headers=ME))
        data = nxt.json()
        if nxt.status_code != 200 or data.get("status") != "active":
            break
        activity = data["current_activity"]["activity"]
        activity_id = str(activity["session_activity_id"])
        check(f"{label} q{step + 1}: served in order, completed_count={step}",
              activity_id == rows[step]["id"] and data["completed_count"] == step, f"{activity_id[:8]} {data['completed_count']}")
        payload = rows[step]["prompt_payload"]
        context = payload.get("context") or {}
        if rows[step].get("learning_object_id"):
            check(f"{label} q{step + 1}: video sentence from the learner's own Library item",
                  context.get("kind") == "video" and context.get("library_item_id") in library_items, json.dumps(context)[:120])
        check(f"{label} q{step + 1}: no answer in what next serves", "correct_option" not in json.dumps(data))
        served.append(activity_id)
        option = rows[step]["expected_response_payload"]["correct_option"]
        submitted = timed("submit", lambda: run.submit(activity_id, option, uuid4()))
        attempt_id = submitted.json()["attempt"]["attempt_id"]
        assessed = timed("assess", lambda: run.client.post(f"{P}/learner/me/attempts/{attempt_id}/assess", headers=ME, json={}))
        check(f"{label} q{step + 1}: answered", submitted.status_code == 200 and assessed.status_code == 200,
              f"{submitted.status_code}/{assessed.status_code} {assessed.text[:120]}")
    check(f"{label}: completed through Quick review's next", nxt.status_code == 200 and data.get("status") == "completed"
          and data.get("completed_count") == len(rows), json.dumps(data)[:200])
    check(f"{label}: every question served once", served == [row["id"] for row in rows])
    session = run.rows("learning_sessions", id=session_id)[0]
    check(f"{label}: session stored completed", session["status"] == "completed", session["status"])
    return rows


def gate(run: base.Run, concepts: list[str]) -> None:
    profile = run.preflight()  # exits unless the learner is clean; nothing is recorded before it passes
    db, learner = run.db, str(run.learner)
    run.state.update(learner=learner, concepts=concepts, other_mode_concepts=[], sessions=[])
    run.save_manifest()
    library_items = {row["id"] for row in run.rows("learner_videos", user_id=run.learner)}
    for concept_id in concepts:
        db.table("saved_concepts").insert({"user_id": learner, "concept_id": concept_id,
                                           "note": f"it-tg:{run.state['run_id']}"}).execute()
    # Other-mode cards due earlier than anything of the run (learner-owned test rows, removed at the end).
    others = [row["id"] for row in (db.table("concepts").select("id").eq("language_code", profile["language_code"])
                                    .limit(OTHER_MODE_CARDS + len(concepts) + 20).execute().data or [])
              if row["id"] not in concepts][:OTHER_MODE_CARDS]
    run.state["other_mode_concepts"] = others
    run.save_manifest()
    old_due = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    db.table("review_states").insert([{"user_id": learner, "concept_id": concept_id, "review_mode": OTHER_MODE,
                                       "due_at": old_due} for concept_id in others]).execute()
    other_mode = set(others)

    batched_reads(run, concepts)
    preview = timed("preview", lambda: run.client.get(f"{P}/learner/me/quick-review", headers=ME))
    check("preview: no due card yet (other-mode cards not counted), at least 10 new",
          preview.json().get("due_count") == 0 and preview.json().get("new_count", 0) >= 10, preview.text[:200])

    # Build latency: start then discard the unanswered batch (no answer, no card), five times.
    for _ in range(4):
        response = timed("start (build)", lambda: run.client.post(f"{P}/learner/me/quick-review/sessions", headers=ME, json={}))
        session_id = str(response.json()["session_id"])
        run.state["sessions"].append(session_id)
        run.save_manifest()
        timed("next", lambda: run.client.get(f"{P}/learner/me/quick-review/sessions/{session_id}/next", headers=ME))
        db.table("learning_sessions").delete().eq("id", session_id).eq("user_id", learner).execute()
    check("discarded batches left no cards", not [row for row in run.rows("review_states", user_id=run.learner)
                                                 if row["review_mode"] == RECOGNITION])

    first = run_batch(run, "batch 1 (new)", expect_due=0, library_items=library_items, other_mode=other_mode)
    answered = {row["concept_id"] for row in first}
    cards = [row for row in run.rows("review_states", user_id=run.learner) if row["review_mode"] == RECOGNITION]
    check("batch 1: one concept_to_meaning card v1 per answered word",
          {row["concept_id"] for row in cards} == answered and all(row["version"] == 1 for row in cards), str(len(cards)))
    for card in cards:
        db.table("review_states").update({"due_at": (datetime.now(UTC) - timedelta(days=1)).isoformat()}) \
            .eq("id", card["id"]).eq("user_id", learner).execute()
    due_reads(run, answered)
    second = run_batch(run, "batch 2 (due)", expect_due=10, library_items=library_items, other_mode=other_mode)
    cards = {row["concept_id"]: row for row in run.rows("review_states", user_id=run.learner)
             if row["review_mode"] == RECOGNITION}
    check("batch 2: each due card moved once (v2) with two review events",
          all(cards[row["concept_id"]]["version"] == 2 and run.events(cards[row["concept_id"]]) == 2 for row in second),
          str({cards[row["concept_id"]]["version"] for row in second}))
    check("other-mode cards untouched", all(row["version"] == 0 for row in run.rows("review_states", user_id=run.learner)
                                            if row["review_mode"] == OTHER_MODE))
    check("no ConceptMastery row for the learner (M1 boundary)",
          not run.rows("concept_mastery", user_id=run.learner))


if __name__ == "__main__":
    main()
