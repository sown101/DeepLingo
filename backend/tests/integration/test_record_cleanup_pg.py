"""Record-trial cleanup on a real local PostgreSQL with the full migration chain.

The trial's own reads and writes go through the same statements the production adapters use (`trial_state`,
`cancel_intent`, `fail_region`, `delete`, `cost_calls`), run as the application role `service_role`, so the real
constraints are exercised: a cancel that omitted `last_error_at` is refused by the database.

Each test builds the before-state (old rows that must survive), takes the snapshot, creates the trial's rows, and then
runs cleanup. Skipped unless DEEPLINGO_IT_PG_RUNTIME is set.
"""
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from tests.integration.test_budget_pipeline_pg import (  # noqa: F401 - fixtures and the environment gate
    RUNTIME,
    app_db,
    owner,
    pg_chain,
    registry,
)

pytestmark = pytest.mark.skipif(not RUNTIME, reason="set DEEPLINGO_IT_PG_RUNTIME to a disposable local PostgreSQL")

if RUNTIME:
    import psycopg2

    from scripts.platform import smoke_ai_cost_record_dev as trial

DB_HOST = "local-disposable"
TOKEN = "33333333-3333-4333-8333-333333333333"


class PgTrial:
    """The trial's adapters over PostgreSQL. Same statements as the production adapters; service_role executes them."""

    def __init__(self, app_db, faults=None):
        self.conn = app_db
        self.faults = faults or {}

    def state(self, learner_id, external_id, segment_id):
        empty = {"video_id": None, "library_item_id": None, "regions": {}, "requests": {}, "intents": {}, "events": {}}
        with self.conn.cursor() as cur:
            cur.execute("select id from v3.videos where external_video_id = %s", (external_id,))
            row = cur.fetchone()
            if row is None:
                return empty
            video_id = str(row[0])
            cur.execute("select id from v3.learner_videos where user_id = %s and video_id = %s", (str(learner_id), video_id))
            item = cur.fetchone()
            item_id = None if item is None else str(item[0])
            cur.execute("select id, status, transcript_id, start_segment_id, end_segment_id, support_language_code, "
                        "preparation_version from v3.video_region_preparations where video_id = %s", (video_id,))
            regions = {str(r[0]): {"status": r[1], "transcript_id": str(r[2]), "start_segment_id": str(r[3]),
                                   "end_segment_id": str(r[4]), "support_language_code": r[5],
                                   "preparation_version": r[6]}
                       for r in cur.fetchall()}
            requests = {}
            if regions:
                cur.execute("select region_preparation_id from v3.learner_region_preparation_requests "
                            "where user_id = %s and region_preparation_id = any(%s::uuid[])",
                            (str(learner_id), list(regions)))
                requests = {str(r[0]): str(r[0]) for r in cur.fetchall()}
            cur.execute("select id, stage, state, region_preparation_id from v3.video_work_intents where video_id = %s",
                        (video_id,))
            intents = {str(r[0]): {"stage": r[1], "state": r[2], "region_preparation_id": None if r[3] is None else str(r[3])}
                       for r in cur.fetchall()}
            events = {}
            if item_id:
                cur.execute("select id, segment_id from v3.learner_practice_events where user_id = %s and "
                            "library_item_id = %s and kind = 'region_opened'", (str(learner_id), item_id))
                events = {str(r[0]): str(r[1]) for r in cur.fetchall()}
        return {"video_id": video_id, "library_item_id": item_id, "regions": regions, "requests": requests,
                "intents": intents, "events": events}

    def delete(self, table, match):
        if table == "ai_cost_calls" and "delete_calls" in self.faults:
            raise self.faults.pop("delete_calls")
        clauses =" and ".join(f"{column} = %s" for column in match)
        values = [str(v) for v in match.values()]
        with self.conn.cursor() as cur:
            cur.execute(f"delete from v3.{table} where {clauses}", values)
            return cur.rowcount

    def cancel_intent(self, intent_id):
        if "cancel_intent" in self.faults:
            raise self.faults.pop("cancel_intent")
        now = datetime.now(UTC)
        with self.conn.cursor() as cur:
            cur.execute("update v3.video_work_intents set state = 'failed', claim_token = null, lease_expires_at = null, "
                        "next_retry_at = null, failure_class = 'permanent', failure_code = 'configuration_error', "
                        "last_error_at = %s, completed_at = %s, updated_at = %s "
                        "where id = %s and state in ('pending', 'dispatched', 'running')",
                        (now, now, now, str(intent_id)))
            return cur.rowcount

    def fail_region(self, region_id):
        if "fail_region" in self.faults:
            raise self.faults.pop("fail_region")
        now = datetime.now(UTC)
        with self.conn.cursor() as cur:
            cur.execute("update v3.video_region_preparations set status = 'failed', failure_code = 'preparation_failed', "
                        "retryable = false, completed_at = %s, updated_at = %s "
                        "where id = %s and status in ('pending', 'processing')", (now, now, str(region_id)))
            return cur.rowcount

    def cost_calls(self, region_id):
        with self.conn.cursor() as cur:
            cur.execute("select id from v3.ai_cost_calls where kind = 'region_preparation' and work_key = %s",
                        (str(region_id),))
            return [{"id": str(r[0])} for r in cur.fetchall()]


@pytest.fixture
def learner(owner):
    learner_id = uuid4()
    with owner.cursor() as cur:
        cur.execute("insert into auth.users (id) values (%s)", (str(learner_id),))
        cur.execute("insert into v3.profiles (id) values (%s)", (str(learner_id),))
    yield learner_id
    with owner.cursor() as cur:  # cascades to the profile, the Library item, events and requests
        cur.execute("delete from auth.users where id = %s", (str(learner_id),))


@pytest.fixture
def world(owner, learner, registry):
    """A video with a Library item for the learner, two segments (A old, B the trial's), an older region on A with a
    running intent, a request and a practice event on B that all predate the run."""
    external = f"rec-{uuid4().hex[:10]}"
    with owner.cursor() as cur:
        cur.execute("insert into v3.videos (external_video_id, original_language_code, title, processing_status, "
                    "learning_status) values (%s, 'en', 'record cleanup', 'transcript_ready', 'not_started') "
                    "returning id::text", (external,))
        video = cur.fetchone()[0]
        registry.videos.add(video)
        cur.execute("insert into v3.video_transcripts (video_id, language_code, is_original) values (%s, 'en', true) "
                    "returning id::text", (video,))
        transcript = cur.fetchone()[0]
        segments = []
        for sequence in (1, 2):
            cur.execute("insert into v3.transcript_segments (transcript_id, sequence_number, start_ms, end_ms, text) "
                        "values (%s, %s, %s, %s, 'an old sentence') returning id::text",
                        (transcript, sequence, (sequence - 1) * 4000, sequence * 4000))
            segments.append(cur.fetchone()[0])
        seg_a, seg_b = segments
        cur.execute("insert into v3.learner_videos (user_id, video_id) values (%s, %s) returning id::text",
                    (str(learner), video))
        item = cur.fetchone()[0]
        old_version = f"old-{uuid4().hex[:6]}"
        cur.execute("insert into v3.video_region_preparations (video_id, transcript_id, start_segment_id, end_segment_id, "
                    "start_sequence, end_sequence, support_language_code, preparation_version, status) "
                    "values (%s, %s, %s, %s, 1, 1, 'vi', %s, 'ready') returning id::text",
                    (video, transcript, seg_a, seg_a, old_version))
        old_region = cur.fetchone()[0]
        registry.keys.add(old_region)
        cur.execute("insert into v3.video_work_intents (video_id, stage, generation, state, claim_token, claim_epoch, "
                    "claimed_at, lease_expires_at, region_preparation_id) values (%s, 'region_preparation', 1, 'running', "
                    "%s, 1, now() - interval '1 hour', now() + interval '1 hour', %s) returning id::text",
                    (video, TOKEN, old_region))
        old_intent = cur.fetchone()[0]
        cur.execute("insert into v3.learner_region_preparation_requests (user_id, region_preparation_id) values (%s, %s)",
                    (str(learner), old_region))
        old_event = str(uuid4())
        cur.execute("insert into v3.learner_practice_events (id, user_id, library_item_id, kind, origin, transcript_id, "
                    "segment_id, payload) values (%s, %s, %s, 'region_opened', 'observed', %s, %s, '{}')",
                    (old_event, str(learner), item, transcript, seg_b))
    return SimpleNamespace(video=video, external=external, transcript=transcript, item=item, seg_a=seg_a,
                           seg_b=seg_b, old_region=old_region, old_intent=old_intent, old_event=old_event)



def _trial_rows(app_db, owner, learner, world, registry, *, state="pending", failure_class=None,
                seg=None, with_event=True):
    """What the run creates after the snapshot: a processing region on the trial segment, its intent, the learner's
    request, its practice event, and one ledger call. Written as the owner, the way the admission writes them."""
    region_version = f"trial-{uuid4().hex[:6]}"
    with owner.cursor() as cur:
        cur.execute("insert into v3.video_region_preparations (video_id, transcript_id, start_segment_id, end_segment_id, "
                    "start_sequence, end_sequence, support_language_code, preparation_version, status) "
                    "values (%s, %s, %s, %s, 2, 2, 'vi', %s, 'processing') returning id::text",
                    (world.video, world.transcript, world.seg_b, world.seg_b, region_version))
        region = cur.fetchone()[0]
        registry.keys.add(region)
        cur.execute("insert into v3.video_work_intents (video_id, stage, generation, state, claim_token, claim_epoch, "
                    "claimed_at, lease_expires_at, region_preparation_id, failure_class, failure_code, last_error_at, "
                    "next_retry_at) values (%s, 'region_preparation', 1, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "returning id::text",
                    (world.video, state,
                     TOKEN if state == "running" else None, 1 if state == "running" else 0,
                     datetime.now(UTC) - timedelta(hours=1) if state == "running" else None,
                     datetime.now(UTC) + timedelta(hours=1) if state == "running" else None,
                     region, failure_class, "budget_unavailable" if failure_class else None,
                     datetime.now(UTC) if failure_class else None,
                     datetime.now(UTC) + timedelta(minutes=5) if failure_class == "transient" else None))
        intent = cur.fetchone()[0]
        cur.execute("insert into v3.learner_region_preparation_requests (user_id, region_preparation_id) values (%s, %s)",
                    (str(learner), region))
        event = None
        if with_event:
            event = str(uuid4())
            cur.execute("insert into v3.learner_practice_events (id, user_id, library_item_id, kind, origin, transcript_id, "
                        "segment_id, payload) values (%s, %s, %s, 'region_opened', 'observed', %s, %s, '{}')",
                        (event, str(learner), world.item, world.transcript, world.seg_b))
    # One ledger call for the trial's region, written through the application role as the ledger adapter would.
    call = str(uuid4())
    with app_db.cursor() as cur:
        cur.execute("select v3.reserve_ai_budget(%s::uuid, null::uuid, 'region_preparation', 'gemini', 'it-model', "
                    "'it-v', 0.0028::numeric, 600::integer, %s::uuid)", (call, region))
    return SimpleNamespace(region=region, intent=intent, event=event, call=call, version=region_version,
                           transcript=world.transcript, segment=world.seg_b)


def _expected(trial_rows, world):
    return {"region_id": trial_rows.region, "transcript_id": world.transcript, "start_segment_id": world.seg_b,
            "end_segment_id": world.seg_b, "support_language_code": "vi", "preparation_version": trial_rows.version}


def _cleanup(pg, learner, world, manifest_extra=None, **overrides):
    manifest = {"database_host": DB_HOST, "learner_id": str(learner), "external_id": world.external,
                "segment_id": world.seg_b, "library_item_id": world.item, "created_library_item": False,
                "previous_workspace": None, "snapshot": pg.snapshot,
                "expected_bounds": {"transcript_id": str(world.transcript), "start_segment_id": str(world.seg_b),
                                    "end_segment_id": str(world.seg_b)},
                **(manifest_extra or {})}
    kwargs = dict(delete=pg.delete, trial_state=pg.state, restore_workspace=lambda *a: None,
                  cost_calls=pg.cost_calls, cancel_intent=pg.cancel_intent, fail_region=pg.fail_region,
                  persist_manifest=lambda saved: None)
    kwargs.update(overrides)
    return trial.cleanup_record_trial(manifest, database_host=DB_HOST, learner_id=learner, **kwargs)


def _snapshot(app_db, learner, world):
    return PgTrial(app_db).state(learner, world.external, world.seg_b)


def _intent(owner, intent_id):
    with owner.cursor() as cur:
        cur.execute("select state, claim_token, lease_expires_at, failure_class, failure_code, last_error_at, next_retry_at "
                    "from v3.video_work_intents where id = %s", (intent_id,))
        row = cur.fetchone()
    keys = ("state", "claim_token", "lease", "failure_class", "failure_code", "last_error_at", "next_retry_at")
    return dict(zip(keys, row))


def _region(owner, region_id):
    with owner.cursor() as cur:
        cur.execute("select status, failure_code, retryable from v3.video_region_preparations where id = %s", (region_id,))
        status, code, retryable = cur.fetchone()
    return {"status": status, "failure_code": code, "retryable": retryable}


def _exists(owner, table, column, value):
    with owner.cursor() as cur:
        cur.execute(f"select count(*) from v3.{table} where {column} = %s", (str(value),))
        return cur.fetchone()[0] == 1


@pytest.fixture
def pg(app_db, world, learner):
    adapter = PgTrial(app_db)
    adapter.snapshot = adapter.state(learner, world.external, world.seg_b)  # the before-state, taken before the trial
    return adapter


# --- pending, dispatched, running, retry: each becomes a consistent terminal failure ----------------------------------

@pytest.mark.parametrize("state", ["pending", "dispatched", "running"])
def test_open_trial_work_is_cancelled_consistently_and_old_rows_survive(state, app_db, owner, learner, world, registry, pg):
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state=state)
    removed = _cleanup(pg, learner, world)
    intent = _intent(owner, trial_rows.intent)
    assert intent["state"] == "failed" and intent["claim_token"] is None and intent["lease"] is None
    assert intent["failure_class"] == "permanent" and intent["failure_code"] == "configuration_error"
    assert intent["last_error_at"] is not None
    assert _region(owner, trial_rows.region)["status"] == "failed"  # the region row is shared content: kept
    assert _exists(owner, "video_region_preparations", "id", trial_rows.region)
    assert not _exists(owner, "learner_region_preparation_requests", "region_preparation_id", trial_rows.region)
    assert not _exists(owner, "learner_practice_events", "id", trial_rows.event)
    assert pg.cost_calls(trial_rows.region) == []
    assert removed["work_intents_cancelled"] == 1 and removed["regions_failed"] == 1 and removed["snapshot_intact"]
    # Old rows: the older region, its running intent (claim kept), its request and its event on the same segment.
    assert _intent(owner, world.old_intent)["state"] == "running"
    assert _intent(owner, world.old_intent)["claim_token"] is not None
    assert _region(owner, world.old_region)["status"] == "ready"
    assert _exists(owner, "learner_practice_events", "id", world.old_event)
    assert _exists(owner, "learner_region_preparation_requests", "region_preparation_id", world.old_region)


def test_a_retry_scheduled_intent_is_ended_terminally_by_cleanup(app_db, owner, learner, world, registry, pg):
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state="pending", failure_class="transient")
    _cleanup(pg, learner, world)
    intent = _intent(owner, trial_rows.intent)
    assert intent["state"] == "failed" and intent["next_retry_at"] is None and intent["failure_class"] == "permanent"
    assert _region(owner, trial_rows.region)["status"] == "failed"


def test_a_lost_response_still_cleans_up_from_the_snapshot_without_the_manifest_lists(app_db, owner, learner, world,
                                                                                    registry, pg):
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state="running")
    _cleanup(pg, learner, world, manifest_extra={"region_preparation_ids": [], "work_intent_ids": [],
                                                 "practice_event_ids": []})
    assert _intent(owner, trial_rows.intent)["state"] == "failed"
    assert not _exists(owner, "learner_practice_events", "id", trial_rows.event)
    assert _exists(owner, "learner_practice_events", "id", world.old_event)


# --- refusals and failures leave the data in a known state ----------------------------------------------------------

def test_an_unattributable_new_event_stops_cleanup_before_anything_is_touched(app_db, owner, learner, world, registry, pg):
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state="pending")
    stranger = str(uuid4())
    with owner.cursor() as cur:  # a practice event on another segment, written after the snapshot
        cur.execute("insert into v3.learner_practice_events (id, user_id, library_item_id, kind, origin, transcript_id, "
                    "segment_id, payload) values (%s, %s, %s, 'region_opened', 'observed', %s, %s, '{}')",
                    (stranger, str(learner), world.item, world.transcript, world.seg_a))
    with pytest.raises(SystemExit, match="is not this trial's"):
        _cleanup(pg, learner, world)
    assert _intent(owner, trial_rows.intent)["state"] == "pending"
    assert _exists(owner, "learner_practice_events", "id", trial_rows.event)
    assert _exists(owner, "learner_practice_events", "id", stranger)


def test_a_failure_between_cancelling_the_intent_and_failing_the_region_is_completed_by_running_again(
        app_db, owner, learner, world, registry, pg):
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state="running")
    pg.faults["fail_region"] = OSError("connection reset")
    with pytest.raises(OSError):
        _cleanup(pg, learner, world)
    assert _intent(owner, trial_rows.intent)["state"] == "failed"  # the first step committed
    assert _region(owner, trial_rows.region)["status"] == "processing"  # the second did not
    assert _exists(owner, "learner_practice_events", "id", trial_rows.event)  # nothing was deleted yet
    _cleanup(pg, learner, world)
    assert _region(owner, trial_rows.region)["status"] == "failed"
    assert not _exists(owner, "learner_practice_events", "id", trial_rows.event)
    assert _exists(owner, "learner_practice_events", "id", world.old_event)


def test_running_cleanup_twice_changes_nothing_the_second_time(app_db, owner, learner, world, registry, pg):
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state="running")
    manifest_extra = {"expected_region": _expected(trial_rows, world)}  # the admitted identity a real run records
    first = _cleanup(pg, learner, world, manifest_extra=manifest_extra)
    second = _cleanup(pg, learner, world, manifest_extra=manifest_extra)
    assert first["work_intents_cancelled"] == 1 and second["work_intents_cancelled"] == 0
    assert second["learner_practice_events_removed"] == 0 and second["snapshot_intact"]
    assert _intent(owner, trial_rows.intent)["state"] == "failed"
    assert _region(owner, trial_rows.region)["status"] == "failed"


def test_a_lost_admission_response_and_a_failure_after_the_requests_are_removed_finish_from_the_saved_manifest(
        app_db, owner, learner, world, registry, pg, tmp_path):
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state="running")  # the admission's response was lost
    path = tmp_path / "manifest.json"

    def persist(saved):
        path.write_text(json.dumps(saved, default=str), encoding="utf-8")

    pg.faults["delete_calls"] = OSError("connection reset after the requests were removed")
    with pytest.raises(OSError):  # the manifest holds only what was recorded before the first write
        _cleanup(pg, learner, world, persist_manifest=persist)
    assert not _exists(owner, "learner_region_preparation_requests", "region_preparation_id", trial_rows.region)
    assert not _exists(owner, "learner_practice_events", "id", trial_rows.event)
    assert _intent(owner, trial_rows.intent)["state"] == "failed"
    assert _region(owner, trial_rows.region)["status"] == "failed"

    saved = json.loads(path.read_text(encoding="utf-8"))["verified_identity"]  # the identity was saved before any write
    assert trial_rows.region in saved["regions"] and trial_rows.intent in saved["intents"]
    assert trial_rows.region in saved["requests"] and trial_rows.event in saved["events"]

    removed = _cleanup(pg, learner, world, manifest_extra={"verified_identity": saved})  # reloaded, as after a restart
    assert removed["snapshot_intact"] and pg.cost_calls(trial_rows.region) == []
    assert not _exists(owner, "learner_practice_events", "id", trial_rows.event)
    assert _exists(owner, "learner_practice_events", "id", world.old_event)
    assert _exists(owner, "learner_region_preparation_requests", "region_preparation_id", world.old_region)
    assert _intent(owner, world.old_intent)["state"] == "running"
    assert _region(owner, world.old_region)["status"] == "ready"


def test_the_database_refuses_a_permanent_failure_without_last_error_at(app_db, owner, learner, world, registry):
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state="pending")
    with pytest.raises(psycopg2.Error) as info:
        with owner.cursor() as cur:
            cur.execute("update v3.video_work_intents set state = 'failed', failure_class = 'permanent', "
                        "failure_code = 'configuration_error' where id = %s", (trial_rows.intent,))
    assert info.value.pgcode == "23514"
    assert _intent(owner, trial_rows.intent)["state"] == "pending"


def test_a_second_region_on_the_same_segment_is_never_cancelled(app_db, owner, learner, world, registry, pg):
    """The reproduction: a second region on the trial's segment, with its own intent and no request of the trial's
    learner. With the admitted identity recorded, cleanup refuses before any write and the second region is untouched."""
    trial_rows = _trial_rows(app_db, owner, learner, world, registry, state="pending")
    second_version = f"second-{uuid4().hex[:6]}"
    with owner.cursor() as cur:
        cur.execute("insert into v3.video_region_preparations (video_id, transcript_id, start_segment_id, end_segment_id, "
                    "start_sequence, end_sequence, support_language_code, preparation_version, status) "
                    "values (%s, %s, %s, %s, 2, 2, 'en', %s, 'pending') returning id::text",
                    (world.video, world.transcript, world.seg_b, world.seg_b, second_version))
        second = cur.fetchone()[0]
        registry.keys.add(second)
        cur.execute("insert into v3.video_work_intents (video_id, stage, generation, state, region_preparation_id) "
                    "values (%s, 'region_preparation', 1, 'pending', %s) returning id::text", (world.video, second))
        second_intent = cur.fetchone()[0]
    with pytest.raises(SystemExit, match="unexpected new region"):
        _cleanup(pg, learner, world, manifest_extra={"expected_region": _expected(trial_rows, world)})
    assert _intent(owner, second_intent)["state"] == "pending"
    assert _region(owner, second)["status"] == "pending"
    assert _intent(owner, trial_rows.intent)["state"] == "pending"  # refused before the trial's own work too
    assert _exists(owner, "learner_practice_events", "id", trial_rows.event)


def test_when_admission_created_nothing_another_partys_region_on_the_segment_is_kept_intact(app_db, owner, learner, world,
                                                                                         registry, pg):
    """Codex: the admission created no region. Another party's new region sits on the trial's segment with another
    language and version, and the trial learner has no request for it. Cleanup refuses before any mutation."""
    other_version = f"theirs-{uuid4().hex[:6]}"
    with owner.cursor() as cur:
        cur.execute("insert into v3.video_region_preparations (video_id, transcript_id, start_segment_id, end_segment_id, "
                    "start_sequence, end_sequence, support_language_code, preparation_version, status) "
                    "values (%s, %s, %s, %s, 2, 2, 'en', %s, 'pending') returning id::text",
                    (world.video, world.transcript, world.seg_b, world.seg_b, other_version))
        theirs = cur.fetchone()[0]
        registry.keys.add(theirs)
        cur.execute("insert into v3.video_work_intents (video_id, stage, generation, state, region_preparation_id) "
                    "values (%s, 'region_preparation', 1, 'pending', %s) returning id::text", (world.video, theirs))
        theirs_intent = cur.fetchone()[0]
    with pytest.raises(SystemExit, match="not proven to be the trial's"):
        _cleanup(pg, learner, world)
    assert _intent(owner, theirs_intent)["state"] == "pending"
    assert _region(owner, theirs)["status"] == "pending"
    assert _intent(owner, world.old_intent)["state"] == "running"  # the older work is untouched as well
    assert _exists(owner, "learner_practice_events", "id", world.old_event)


def test_cleanup_does_not_remove_a_pre_existing_intent_of_a_region_it_did_not_create(app_db, owner, learner, world,
                                                                                    registry, pg):
    _trial_rows(app_db, owner, learner, world, registry, state="pending")
    _cleanup(pg, learner, world)
    assert _intent(owner, world.old_intent)["state"] == "running"  # the older region's work is not the trial's
    assert _region(owner, world.old_region)["status"] == "ready"
