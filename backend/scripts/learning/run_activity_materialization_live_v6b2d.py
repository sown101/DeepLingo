"""Authorized development fixture/integration/security companion to the CAS harness.

All content is READ ONLY. Only disposable authenticated principals and their
learner-owned rows are mutated. Private journal stays outside source; published
evidence contains IDs, counts, hashes, exit codes and safe errors only.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from threading import Event
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from smoke_activity_materialization_cas_v6b2d import guard, digest


def table(name):
    from app.platform.supabase import supabase_service
    return supabase_service.schema("v3").table(name)


def rows(name, **filters):
    query = table(name).select("*")
    for key, value in filters.items():
        query = query.eq(key, str(value))
    return query.execute().data or []


def save(path, state):
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


class GroundedFixtureProvider:
    provider_name = "v6b2d_grounded_fixture"
    model_name = "strict-mcq-fixture"

    def __init__(self, request, variant=0):
        self.request, self.variant, self.calls = request, variant, 0

    def generate_structured(self, prompt, response_model, **kwargs):
        self.calls += 1
        concept = self.request.context.concept
        evidence = self.request.context.learning_object.evidence_text
        options = [concept.canonical_text + ": " + concept.sense_key,
                   "Exactly zero", "Only in the distant future", "Only by accident"]
        if self.variant:
            options.reverse()
        return response_model.model_validate({
            "question": f"What does {evidence} mean {'in this occurrence' if self.variant else 'here'}?",
            "options": options, "correct_option": 3 if self.variant else 0,
            "explanation": f"The occurrence uses {concept.canonical_text} in its trusted sense.",
            "source_span": evidence,
        })


def services(state):
    from app.bootstrap.wiring import learning as wiring
    from app.bootstrap.wiring.identity import get_jwt_verifier
    from app.modules.learning.application.generation import AIActivityGenerator
    from app.modules.learning.application.validation import ActivityValidationService
    from app.modules.learning.application.persistence import ActivityPersistenceService
    from app.modules.learning.application.execution import ExecutionDeliveryService
    from app.modules.learning.infrastructure.session_activities import SessionActivityRepository
    from app.platform.supabase import supabase_service
    user = get_jwt_verifier().verify(state["token"])
    if str(user.id) != state["user_id"]:
        raise RuntimeError("Wrong fixture principal")
    generation = wiring.get_activity_generation_service()
    generate_calls = []

    def generate(current_user, activity_id):
        request = generation.build_request(current_user, activity_id)
        from app.kernel.activity_types import ActivityType
        if request.activity_type != ActivityType.MCQ:
            result = generation.generator.generate(request)
            generate_calls.append({"activity_id": str(activity_id), "provider_calls": 0})
            return result
        provider = GroundedFixtureProvider(request)
        result = AIActivityGenerator(provider=provider, max_retries=0).generate(request)
        generate_calls.append({"activity_id": str(activity_id), "provider_calls": provider.calls})
        return result

    generation.generate = generate
    validation = ActivityValidationService(generation_service=generation)
    persistence = ActivityPersistenceService(generation_service=generation, activities=SessionActivityRepository(supabase_service))
    execution = ExecutionDeliveryService(generation_service=generation)
    candidates = wiring.get_review_candidate_service()
    eligibility = wiring.get_review_eligibility_service(candidates)
    scoring = wiring.get_review_scoring_service(eligibility)
    selection = wiring.get_review_selection_service(scoring)
    context = wiring.get_review_context_resolver(selection)
    mapper = wiring.get_review_activity_mapper(context)
    review = wiring.get_review_activity_materialization_service(mapper, generation, validation, persistence, execution)
    return user, generation, validation, persistence, execution, review, generate_calls


def setup(args):
    from app.platform.config import settings
    import httpx
    runtime = Path(tempfile.mkdtemp(prefix="deeplingo-v6b2d-fixtures-"))
    path = runtime / "manifest.json"
    state = {"authorized_round": "6B-2D", "project_ref": "sqlcckgdfxyrepqawahn",
             "nonce": str(uuid4()), "users": [], "cases": {}, "sessions": [], "runtime": str(runtime)}
    guard({**state, "user_id": str(uuid4())}, args.authorized_development_6b2d)
    save(path, state)
    print(json.dumps({"runtime": str(runtime), "phase": "fixture_setup"}), flush=True)
    admin = {"apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
             "Authorization": "Bearer " + settings.SUPABASE_SERVICE_ROLE_KEY}
    for label in ("A", "B"):
        fixture = {"label": label, "email": f"v6b2d-{state['nonce']}-{label.lower()}@example.invalid",
                   "password": secrets.token_hex(20)}
        state["users"].append(fixture)
        save(path, state)  # Journal identity before mutation; do not blindly recreate after ambiguity.
        response = httpx.post(settings.SUPABASE_URL + "/auth/v1/admin/users", headers=admin,
            json={"email": fixture["email"], "password": fixture["password"], "email_confirm": True,
                  "user_metadata": {"display_name": "V6B2D_" + state["nonce"]}}, timeout=30)
        if response.status_code not in (200, 201):
            raise RuntimeError("Fixture Auth creation HTTP " + str(response.status_code))
        fixture["user_id"] = response.json()["id"]
        save(path, state)
        table("profiles").insert({"id": fixture["user_id"], "display_name": "V6B2D_" + state["nonce"]}).execute()
        table("user_language_preferences").insert({"user_id": fixture["user_id"], "language_code": "en",
            "support_language_code": "vi"}).execute()
        response = httpx.post(settings.SUPABASE_URL + "/auth/v1/token?grant_type=password",
            headers={"apikey": settings.SUPABASE_KEY}, json={"email": fixture["email"], "password": fixture["password"]}, timeout=30)
        if response.status_code != 200:
            raise RuntimeError("Fixture sign-in HTTP " + str(response.status_code))
        fixture["token"] = response.json()["access_token"]
        save(path, state)
    state.update(user_id=state["users"][0]["user_id"], token=state["users"][0]["token"])
    state["learning_object_id"] = "8468146d-ee1b-44e9-939b-099188b1d2e5"
    source = rows("learning_objects", id=state["learning_object_id"])[0]
    state.update(concept_id=source["concept_id"], video_id=source["video_id"])
    save(path, state)
    user, generation, validation, _, _, _, _ = services(state)
    from app.modules.learning.application.generation import AIActivityGenerator
    for label in ("different", "same", "before", "after"):
        sid, aid = str(uuid4()), str(uuid4())
        state["sessions"].append(sid)
        state["cases"][label] = {"activity_id": aid, "session_id": sid}
        save(path, state)
        table("learning_sessions").insert({"id": sid, "user_id": state["user_id"], "language_code": "en",
            "type": "practice", "goal": {"fixture_round": "6B-2D", "fixture_nonce": state["nonce"]}}).execute()
        table("session_activities").insert({"id": aid, "session_id": sid, "concept_id": source["concept_id"],
            "learning_object_id": source["id"], "activity_type": "mcq", "position": 1}).execute()
        for key, variant in (("x", 0), ("y", 0 if label == "same" else 1)):
            request = generation.build_request(user, UUID(aid))
            provider = GroundedFixtureProvider(request, variant)
            generated = AIActivityGenerator(provider=provider, max_retries=0).generate(request).generated_activity
            checked = validation.validate(user, UUID(aid), generated)
            if checked.validated_activity is None:
                raise RuntimeError("Grounded fixture validation rejected: " + ",".join(checked.reasons))
            state["cases"][label][key] = generated.model_dump(mode="json")
            save(path, state)
    print(json.dumps({"runtime": str(runtime), "fixture_users": [x["user_id"] for x in state["users"]],
                      "provider_fixture_calls": 8, "status": "fixtures_ready"}))


def review_actor(args, state, path):
    user, generation, _, _, _, review, calls = services(state)
    aid = UUID(state["review_activity_id"])
    if args.action == "review-crash":
        def die_before_activation(**kwargs):
            save(path.parent / "review-before-death.json", {"provider_calls": sum(x["provider_calls"] for x in calls),
                "activity_id": str(aid), "boundary": "after CAS commit before activation"})
            os._exit(73)
        review.materializations.mark_active = die_before_activation
    result = review.materialize_reserved_activity(user, aid)
    save(path.parent / "review-resume.json", {"status": result.status,
        "activity_id": str(aid), "execution_hash": digest(result.activity.model_dump(mode="json")),
        "provider_calls": sum(x["provider_calls"] for x in calls)})


def supplement(args, state, path):
    from app.platform.config import settings
    from app.platform.supabase import supabase_service as db
    from app.bootstrap.wiring.learning import get_video_learning_service
    from app.bootstrap.wiring.learning import get_planner_service
    from app.modules.review.domain.models import ReviewMode
    from app.modules.review.domain.models import initial_review_state
    from app.modules.content.infrastructure.repositories.learner_videos import (
        LearnerVideoRepository,
    )
    import httpx
    user, generation, validation, persistence, execution, review, calls = services(state)
    report_path = ROOT / "docs/architecture/backend/activity-materialization-supplement-v6b2d.json"
    evidence = json.loads(report_path.read_text()) if report_path.exists() else {
        "project_ref": state["project_ref"], "gates": {}, "audit": {}}

    def gate(label, value):
        evidence["gates"][label] = value
        save(report_path, evidence)

    def rpc(name, payload):
        return db.schema("v3").rpc(name, payload).execute().data

    aid = state["cases"]["different"]["activity_id"]
    canonical = rows("session_activities", id=aid)[0]
    baseline = digest([canonical["prompt_payload"], canonical["expected_response_payload"]])
    rpc_payload = {"p_user_id": state["user_id"], "p_session_activity_id": aid,
                   "p_prompt_payload": canonical["prompt_payload"], "p_expected_response_payload": canonical["expected_response_payload"]}
    rest = settings.SUPABASE_URL + "/rest/v1/"
    for role, token in (("anon", settings.SUPABASE_KEY), ("authenticated", state["token"]),
                        ("wrong_owner", state["users"][1]["token"])):
        headers = {"apikey": settings.SUPABASE_KEY, "Authorization": "Bearer " + token,
                   "Content-Profile": "v3", "Accept-Profile": "v3"}
        response = httpx.post(rest + "rpc/materialize_session_activity_if_absent", headers=headers, json=rpc_payload, timeout=30)
        if response.status_code not in (401, 403):
            raise RuntimeError("Role unexpectedly has CAS RPC execute")
        denied = {"rpc_http": response.status_code, "rpc_code": response.json().get("code")}
        response = httpx.patch(rest + "session_activities?id=eq." + aid, headers=headers,
            json={"prompt_payload": {"forged": True}, "expected_response_payload": {"correct_option": 3}}, timeout=30)
        if response.status_code not in (401, 403):
            raise RuntimeError("Role unexpectedly has materialization table UPDATE")
        denied.update(table_http=response.status_code, table_code=response.json().get("code"))
        gate(role + "_db_write_denied", denied)
    errors = {}
    patches = {"prompt": {"prompt_payload": {**canonical["prompt_payload"], "question": "overwritten"}},
               "expected": {"expected_response_payload": {"correct_option": 3}},
               "identity": {"session_id": state["cases"]["same"]["session_id"]},
               "concept_binding": {"concept_id": "53a24597-033f-461e-95f7-4c8e8ad02ed5"},
               "provenance": {"prompt_payload": {**canonical["prompt_payload"], "_materialization":
                    {**canonical["prompt_payload"]["_materialization"], "provenance": {"forged": True}}}}}
    for name, patch in patches.items():
        try:
            table("session_activities").update(patch).eq("id", aid).execute()
            raise RuntimeError("Immutable overwrite succeeded")
        except Exception as exc:
            if getattr(exc, "code", None) != "23514":
                raise
            errors[name] = exc.code
    try:
        table("session_activities").upsert({**canonical, "prompt_payload": {"forged": True}}, on_conflict="id").execute()
        raise RuntimeError("Immutable upsert succeeded")
    except Exception as exc:
        if getattr(exc, "code", None) != "23514":
            raise
        errors["upsert"] = exc.code
    table("session_activities").update({"prompt_payload": canonical["prompt_payload"]}).eq("id", aid).execute()
    table("session_activities").update({"status": "completed"}).eq("id", aid).execute()
    table("session_activities").update({"status": "active"}).eq("id", aid).execute()
    if digest([rows("session_activities", id=aid)[0]["prompt_payload"], rows("session_activities", id=aid)[0]["expected_response_payload"]]) != baseline:
        raise RuntimeError("Canonical changed during security proof")
    gate("immutable_bypass_rejection", {"codes": errors, "same_value_and_status_only_allowed": True, "stable_hash": baseline})
    receipt = rpc("materialize_session_activity_if_absent", rpc_payload)
    if receipt["installed"]:
        raise RuntimeError("Existing canonical unexpectedly replaced")
    gate("service_rpc_reuses", {"installed": False, "row_id": receipt["activity"]["id"]})
    wrong = {**rpc_payload, "p_user_id": state["users"][1]["user_id"]}
    try:
        rpc("materialize_session_activity_if_absent", wrong)
        raise RuntimeError("Wrong principal service command accepted")
    except Exception as exc:
        if getattr(exc, "message", None) != "activity_materialization_conflict: activity_not_found":
            raise
    gate("service_wrong_owner_closed", True)

    association = LearnerVideoRepository(db).upsert_for_user(user_id=user.id, video_id=UUID(state["video_id"]))
    practice = get_video_learning_service(get_planner_service(), generation, validation, persistence, execution)
    started = practice.start_or_resume(user, association.id)
    state["sessions"].append(str(started.session_id))
    save(path, state)
    session = rows("learning_sessions", id=started.session_id)[0]
    table("learning_sessions").update({"goal": {**session["goal"], "fixture_round": "6B-2D", "fixture_nonce": state["nonce"]}}).eq("id", str(started.session_id)).execute()
    first = practice.next_activity(user, started.session_id)
    second = practice.next_activity(user, started.session_id)
    if first.current_activity is None or first.current_activity != second.current_activity:
        raise RuntimeError("Actual Practice next/retry did not converge")
    paid = first.current_activity.activity.session_activity_id
    prow = rows("session_activities", id=paid)[0]
    gate("actual_practice_deterministic_cache", {"session_id": str(started.session_id), "activity_id": str(paid),
        "activity_type": prow["activity_type"], "payload_hash": digest(prow["prompt_payload"]),
        "expected_hash": digest(prow["expected_response_payload"]), "calls": calls[:]})

    for cid in (state["concept_id"], "53a24597-033f-461e-95f7-4c8e8ad02ed5"):
        if rows("review_states", user_id=user.id, concept_id=cid, review_mode=ReviewMode.CONCEPT_TO_MEANING.value):
            continue
        rs = initial_review_state(user_id=user.id, concept_id=UUID(cid), review_mode=ReviewMode.CONCEPT_TO_MEANING,
                                  due_at=datetime.now(UTC))
        data = rs.model_dump(mode="json", exclude_none=True, by_alias=True)
        data["id"] = str(uuid4())
        state.setdefault("review_states", []).append(data["id"])
        save(path, state)
        table("review_states").insert(data).execute()
    reservation = review.reserve_for_identity(current_user=user, concept_id=UUID(state["concept_id"]), review_mode=ReviewMode.CONCEPT_TO_MEANING)
    state["review_activity_id"] = str(reservation.session_activity_id)
    state["sessions"].append(str(reservation.learning_session_id))
    save(path, state)
    log = (path.parent / "review-actor.log").open("ab")
    try:
        phases = (("review-crash", 73), ("review-resume", 0))
        if "review_committed_before_activation" in evidence["gates"]:
            committed_hash = evidence["gates"]["review_committed_before_activation"]["payload_pair_hash"]
            rm = rows("review_materializations", session_activity_id=reservation.session_activity_id)[0]
            review.materializations.mark_failed(materialization_id=UUID(rm["id"]), user_id=user.id,
                session_activity_id=reservation.session_activity_id, reason="fixture competing failure")
            after_failure = rows("review_materializations", id=rm["id"])[0]
            if {k: v for k, v in after_failure.items() if k != "updated_at"} != {k: v for k, v in rm.items() if k != "updated_at"}:
                raise RuntimeError("Failure writer changed committed reservation")
            gate("review_failure_writer_preserves_committed", {"status_metadata_unchanged": True, "updated_at_may_change": True})
            phases = (("review-resume", 0),)
        for action, expected_code in phases:
            process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--authorized-development-6b2d",
                "--action", action, "--runtime", str(path.parent)], cwd=ROOT, stdout=log, stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            try:
                code = process.wait(timeout=90)
            except Exception:
                process.terminate(); process.wait(timeout=20); raise
            if code != expected_code:
                raise RuntimeError("Review actor exit " + str(code))
            rrow = rows("session_activities", id=reservation.session_activity_id)[0]
            rm = rows("review_materializations", session_activity_id=reservation.session_activity_id)[0]
            if action == "review-crash":
                if not rrow["prompt_payload"] or rm["status"] != "reserved":
                    raise RuntimeError("Review crash boundary not proven")
                committed_hash = digest([rrow["prompt_payload"], rrow["expected_response_payload"]])
                gate("review_committed_before_activation", {"exit": code, "reservation_status": rm["status"],
                    "payload_pair_hash": committed_hash, **json.loads((path.parent / "review-before-death.json").read_text())})
                review.materializations.mark_failed(materialization_id=UUID(rm["id"]), user_id=user.id,
                    session_activity_id=reservation.session_activity_id, reason="fixture competing failure")
                after_failure = rows("review_materializations", id=rm["id"])[0]
                if {k: v for k, v in after_failure.items() if k != "updated_at"} != {k: v for k, v in rm.items() if k != "updated_at"}:
                    raise RuntimeError("Failure writer changed committed reservation")
                gate("review_failure_writer_preserves_committed", {"status_metadata_unchanged": True, "updated_at_may_change": True})
            else:
                if rm["status"] != "active" or digest([rrow["prompt_payload"], rrow["expected_response_payload"]]) != committed_hash:
                    raise RuntimeError("Review recovery changed canonical")
                gate("review_restart_recovery", json.loads((path.parent / "review-resume.json").read_text()))
    finally:
        log.close()

    other = review.reserve_for_identity(current_user=user, concept_id=UUID("53a24597-033f-461e-95f7-4c8e8ad02ed5"), review_mode=ReviewMode.CONCEPT_TO_MEANING)
    state["sessions"].append(str(other.learning_session_id)); save(path, state)
    _, losing_generation, _, _, _, losing_review, _ = services(state)
    entered, committed = Event(), Event()
    def losing_generate(*unused):
        entered.set()
        if not committed.wait(timeout=45):
            raise TimeoutError("Success did not commit")
        raise TimeoutError("Injected provider failure after competing commit")
    losing_generation.generate = losing_generate
    with ThreadPoolExecutor(max_workers=1) as pool:
        loser = pool.submit(losing_review._materialize_reservation, user, other)
        if not entered.wait(timeout=20):
            raise RuntimeError("Losing generator did not start")
        try:
            winner = review._materialize_reservation(user, other)
        finally:
            committed.set()
        reconciled = loser.result()
    if winner.activity != reconciled.activity:
        raise RuntimeError("Failed generator did not reconcile canonical")
    gate("provider_failure_concurrent_success", {"activity_id": str(other.session_activity_id),
        "winner_execution_hash": digest(winner.activity.model_dump(mode="json")), "loser_reconciled": True})
    for session in rows("learning_sessions", user_id=state["user_id"]):
        evidence["audit"][session["id"]] = [{"activity_id": x["id"], "row_count": 1,
            "payload_hash": digest(x["prompt_payload"]), "expected_hash": digest(x["expected_response_payload"]),
            "review_mode": x["review_mode"], "review_state_id": x["review_state_id"],
            "source_review_state_version": x["source_review_state_version"]} for x in rows("session_activities", session_id=session["id"])]
    evidence["provider_calls"] = calls
    evidence["verdict"] = "PASS"
    save(report_path, evidence)
    print(json.dumps({"status": "supplement_pass", "gate_count": len(evidence["gates"])}))


def extended(args, state, path):
    """Additional permission calls and malformed durable-state HTTP readback."""
    from app.platform.config import settings
    from app.main import app
    from fastapi.testclient import TestClient
    import httpx
    import copy
    evidence = {"project_ref": state["project_ref"], "gates": {}}
    aid = state["cases"]["different"]["activity_id"]
    candidate = state["cases"]["different"]["x"]
    before = rows("session_activities", id=aid)[0]
    for role, token in (("anon", settings.SUPABASE_KEY), ("authenticated", state["token"])):
        headers = {"apikey": settings.SUPABASE_KEY, "Authorization": "Bearer " + token,
                   "Content-Profile": "v3", "Accept-Profile": "v3"}
        denied = {}
        for name, payload in (
            ("reserve_review_materialization", {"p_payload": {}}),
            ("mark_review_materialization_active", {"p_materialization_id": str(uuid4()),
                "p_user_id": state["user_id"], "p_session_activity_id": aid}),
            ("mark_review_materialization_failed", {"p_materialization_id": str(uuid4()),
                "p_user_id": state["user_id"], "p_session_activity_id": aid, "p_reason": "fixture"}),
        ):
            response = httpx.post(settings.SUPABASE_URL + "/rest/v1/rpc/" + name,
                headers=headers, json=payload, timeout=30)
            if response.status_code not in (401, 403) or response.json().get("code") != "42501":
                raise RuntimeError("Legacy mutation RPC permission not denied")
            denied[name] = response.status_code
        evidence["gates"][role + "_legacy_rpc_denied"] = denied
    with TestClient(app, raise_server_exceptions=False) as client:
        prefix = "/api/v1/v3/learner/me/session-activities/"
        cases = (("anonymous", {}, 401),
                 ("wrong_owner", {"Authorization": "Bearer " + state["users"][1]["token"]}, 422))
        for label, headers, expected in cases:
            statuses = [client.get(prefix + aid + "/execute", headers=headers).status_code,
                client.post(prefix + aid + "/persist", headers=headers,
                    json={"generated_activity": candidate}).status_code]
            if statuses != [expected, expected]:
                raise RuntimeError("HTTP principal isolation failed")
            evidence["gates"][label + "_http"] = statuses
        headers = {"Authorization": "Bearer " + state["token"]}
        response = client.post(prefix + aid + "/persist", headers=headers,
            json={"generated_activity": candidate, "score": 1, "user_id": state["users"][1]["user_id"],
                  "expected_response_payload": {"forged": True}, "prompt_payload": {"forged": True}})
        if response.status_code != 200 or response.json()["status"] != "reused":
            raise RuntimeError("Authority injection changed cache reuse")
        if rows("session_activities", id=aid)[0] != before:
            raise RuntimeError("Non-authoritative client fields changed canonical row")
        evidence["gates"]["client_authority_not_used"] = {"http": 200, "status": "reused",
            "note": "Existing transport ignores unknown top-level fields; they cannot author persistence."}
        sid, bad_id = str(uuid4()), str(uuid4())
        state["sessions"].append(sid)
        state["malformed_activity_id"] = bad_id
        save(path, state)
        table("learning_sessions").insert({"id": sid, "user_id": state["user_id"], "language_code": "en",
            "type": "practice", "goal": {"fixture_round": "6B-2D", "fixture_nonce": state["nonce"]}}).execute()
        table("session_activities").insert({"id": bad_id, "session_id": sid, "concept_id": state["concept_id"],
            "learning_object_id": state["learning_object_id"], "activity_type": "mcq", "position": 1}).execute()
        # Deliberate first-write corruption on an exclusively owned disposable row.
        # Existing JSON-object constraints intentionally don't duplicate canonical grading validation.
        table("session_activities").update({"prompt_payload": {"malformed_fixture": True},
            "expected_response_payload": {"correct_option": 0}}).eq("id", bad_id).execute()
        bad_row = rows("session_activities", id=bad_id)[0]
        supplied = copy.deepcopy(candidate)
        supplied["session_activity_id"] = bad_id
        statuses = [client.get(prefix + bad_id + "/execute", headers=headers).status_code,
            client.post(prefix + bad_id + "/persist", headers=headers,
                json={"generated_activity": supplied}).status_code]
        if statuses != [422, 422] or rows("session_activities", id=bad_id)[0] != bad_row:
            raise RuntimeError("Malformed durable materialization did not fail closed")
        evidence["gates"]["malformed_db_readback"] = {"activity_id": bad_id,
            "http_statuses": statuses, "unchanged_pair_hash": digest([bad_row["prompt_payload"], bad_row["expected_response_payload"]])}
    evidence["verdict"] = "PASS"
    save(ROOT / "docs/architecture/backend/activity-materialization-extended-v6b2d.json", evidence)
    print(json.dumps({"status": "extended_pass", "gate_count": len(evidence["gates"])}))


def cleanup(args, state, path):
    from app.platform.config import settings
    import httpx
    admin = {"apikey": settings.SUPABASE_SERVICE_ROLE_KEY, "Authorization": "Bearer " + settings.SUPABASE_SERVICE_ROLE_KEY}
    result = {"project_ref": state["project_ref"], "users": [], "shared_content_deleted": False}
    for fixture in state["users"]:
        uid = fixture.get("user_id")
        if not uid:
            raise RuntimeError("Ambiguous Auth setup needs exact identity reconciliation")
        response = httpx.get(settings.SUPABASE_URL + "/auth/v1/admin/users/" + uid, headers=admin, timeout=30)
        if response.status_code != 200 or response.json().get("user_metadata", {}).get("display_name") != "V6B2D_" + state["nonce"]:
            raise RuntimeError("Cleanup principal is not this exclusive fixture")
        sessions = rows("learning_sessions", user_id=uid)
        for session in sessions:
            # This principal was created exclusively by this manifest; no shared learner rows.
            table("learning_sessions").delete().eq("id", session["id"]).eq("user_id", uid).execute()
            if rows("session_activities", session_id=session["id"]):
                raise RuntimeError("Activity residue")
        # Retire disposable sessions before Auth deletion (deletion alone doesn't revoke JWTs).
        httpx.post(settings.SUPABASE_URL + "/auth/v1/logout?scope=global",
            headers={"apikey": settings.SUPABASE_KEY, "Authorization": "Bearer " + fixture["token"]}, timeout=30)
        table("profiles").delete().eq("id", uid).execute()
        response = httpx.delete(settings.SUPABASE_URL + "/auth/v1/admin/users/" + uid, headers=admin, timeout=30)
        if response.status_code not in (200, 204):
            raise RuntimeError("Auth cleanup failed")
        residue = {name: len(rows(name, user_id=uid)) for name in (
            "learning_sessions", "review_states", "review_materializations", "learner_videos",
            "user_language_preferences", "attempts", "assessment_applications")}
        residue["profiles"] = len(rows("profiles", id=uid))
        if any(residue.values()):
            raise RuntimeError("Fixture-owned residue")
        result["users"].append({"id": uid, "residue": residue})
    save(ROOT / "docs/architecture/backend/activity-materialization-cleanup-v6b2d.json", result)
    path.unlink()  # Exact task-created credential journal, after verified cleanup.
    print(json.dumps({"status": "cleanup_pass", "users": [x["id"] for x in result["users"]]}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--authorized-development-6b2d", action="store_true")
    parser.add_argument("--action", choices=["setup", "supplement", "extended", "review-crash", "review-resume", "cleanup"], required=True)
    parser.add_argument("--runtime", type=Path)
    args = parser.parse_args()
    if not args.authorized_development_6b2d:
        parser.error("Separate 6B-2D owner authorization required")
    if args.action == "setup":
        setup(args); return
    path = args.runtime.resolve() / "manifest.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    guard(state, args.authorized_development_6b2d)
    if args.action.startswith("review-"):
        review_actor(args, state, path)
    elif args.action == "supplement":
        supplement(args, state, path)
    elif args.action == "extended":
        extended(args, state, path)
    else:
        cleanup(args, state, path)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("6B-2D companion stopped: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(1)
