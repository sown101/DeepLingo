"""Guarded 6B-2D live HTTP/process proof. PREPARED, NOT RUN ON HOSTED.

Owner-supplied private manifest contains disposable JWT + four fresh activities,
validated generated candidates X/Y and exact owned session IDs/nonces. No content
creation/deletion, migration, queue operation, provider call or unrelated PID kill.
See the 6B-2D runbook before authorizing or preparing that manifest.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
PROJECT = "sqlcckgdfxyrepqawahn"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def guard(manifest, authorized):
    # Called before all hosted reads/writes. CLI acknowledgement is NOT owner permission.
    if not __debug__:
        raise RuntimeError("Proof assertions must not be disabled")
    if not authorized or manifest.get("authorized_round") != "6B-2D":
        raise RuntimeError("Separate owner authorization for 6B-2D is required")
    from app.platform.config import settings
    if (settings.ENVIRONMENT != "development" or manifest.get("project_ref") != PROJECT
            or urlsplit(settings.SUPABASE_URL).hostname != PROJECT + ".supabase.co"):
        raise RuntimeError("Wrong environment or project")
    UUID(manifest["user_id"])
    UUID(manifest["nonce"])


def serve(args, manifest):
    guard(manifest, args.authorized_development_6b2d)
    from app.main import app
    from app.bootstrap.wiring.learning import (
        get_activity_persistence_service,
        get_activity_generation_service,
    )
    from app.modules.learning.application.persistence import ActivityPersistenceService
    from app.modules.learning.infrastructure.session_activities import SessionActivityRepository
    from app.platform.supabase import supabase_service
    from fastapi import Depends
    import uvicorn

    class FaultRepository(SessionActivityRepository):
        def materialize_if_absent(self, **kwargs):
            allowed_ids = {case["activity_id"] for case in manifest["cases"].values()}
            if str(kwargs["user_id"]) != manifest["user_id"] or str(kwargs["activity_id"]) not in allowed_ids:
                raise RuntimeError("Outside manifest-owned fixture scope")
            row = self.get_by_id(kwargs["activity_id"])
            session = self.client.schema("v3").table("learning_sessions").select("goal").eq(
                "id", str(row.session_id)).eq("user_id", manifest["user_id"]).execute().data or []
            if (len(session) != 1 or session[0]["goal"].get("fixture_round") != "6B-2D"
                    or session[0]["goal"].get("fixture_nonce") != manifest["nonce"]):
                raise RuntimeError("Outside manifest-owned session scope")
            Path(args.ready).touch()
            deadline = time.monotonic() + 30
            while not Path(args.release).exists():
                if time.monotonic() > deadline:
                    raise TimeoutError("Harness release timed out")
                time.sleep(.05)
            if args.fault == "before":
                os._exit(71)  # Real process death, no CAS executed.
            result = super().materialize_if_absent(**kwargs)
            if args.fault == "after":
                os._exit(72)  # RPC receipt proves commit; HTTP response not delivered.
            return result

    def persistence(generation=Depends(get_activity_generation_service)):
        return ActivityPersistenceService(generation_service=generation,
            activities=FaultRepository(supabase_service))

    app.dependency_overrides[get_activity_persistence_service] = persistence
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_level="critical")


def run(args, manifest):
    guard(manifest, args.authorized_development_6b2d)
    import httpx
    from app.bootstrap.wiring.identity import get_jwt_verifier
    from app.platform.supabase import supabase_service as db
    from app.bootstrap.wiring.learning import get_activity_generation_service
    from app.modules.learning.domain.activity import GeneratedActivity
    from app.modules.learning.application.validation import ActivityValidationService

    user = get_jwt_verifier().verify(manifest["token"])
    if str(user.id) != manifest["user_id"]:
        raise RuntimeError("Manifest JWT principal mismatch")
    if set(manifest["cases"]) != {"different", "same", "before", "after"}:
        raise RuntimeError("Manifest must supply four independent fresh cases")
    if len({case["activity_id"] for case in manifest["cases"].values()}) != 4:
        raise RuntimeError("Cases must target four distinct activities")
    directory = Path(tempfile.mkdtemp(prefix="deeplingo-v6b2d-"))
    owned = []
    streams = []
    report = {"project_ref": PROJECT, "round": "6B-2D", "gates": {}, "audit": {},
              "live_provider_calls": 0, "runtime_directory": str(directory)}
    headers = {"Authorization": "Bearer " + manifest["token"]}

    def rows(table, **filters):
        query = db.schema("v3").table(table).select("*")
        for key, value in filters.items():
            query = query.eq(key, str(value))
        return query.execute().data or []

    def wait(predicate, label, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.1)
        raise RuntimeError("Timed out: " + label)

    def start(label, release, fault="none"):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        ready = directory / (label + ".ready")
        stream = (directory / (label + ".log")).open("ab")
        streams.append(stream)
        process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
            "--authorized-development-6b2d", "--manifest", str(args.manifest.resolve()),
            "--serve", "--port", str(port), "--ready", str(ready), "--release", str(release),
            "--fault", fault], cwd=ROOT, stdout=stream, stderr=stream,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        owned.append(process)
        base = f"http://127.0.0.1:{port}"

        def healthy():
            if process.poll() is not None:
                raise RuntimeError("Owned API process exited during readiness")
            try:
                return httpx.get(base + "/docs", timeout=1).status_code == 200
            except httpx.TransportError:
                return False

        wait(healthy, "API readiness")
        return process, base, ready

    def post(base, aid, candidate):
        try:
            response = httpx.post(base + f"/api/v1/v3/learner/me/session-activities/{aid}/persist",
                headers=headers, json={"generated_activity": candidate}, timeout=45)
            if response.status_code != 200:
                raise RuntimeError("Persist HTTP " + str(response.status_code))
            return response.json()
        except httpx.TransportError:
            return {"receipt_lost": True}

    def execution(base, aid):
        response = httpx.get(base + f"/api/v1/v3/learner/me/session-activities/{aid}/execute",
            headers=headers, timeout=20)
        if response.status_code != 200:
            raise RuntimeError("Execution HTTP " + str(response.status_code))
        return response.json()

    sessions = set()
    storage_candidates = {}
    try:
        # Validate ownership/nonces, empty rows, and proposals before any CAS.
        generation = get_activity_generation_service()
        validator = ActivityValidationService(generation_service=generation)
        for case in manifest["cases"].values():
            aid = UUID(case["activity_id"])
            activity = rows("session_activities", id=aid)
            if len(activity) != 1 or activity[0]["prompt_payload"] or activity[0]["expected_response_payload"] is not None:
                raise RuntimeError("Case is not a fresh activity")
            session = rows("learning_sessions", id=activity[0]["session_id"], user_id=user.id)
            if (len(session) != 1 or session[0]["goal"].get("fixture_round") != "6B-2D"
                    or session[0]["goal"].get("fixture_nonce") != manifest["nonce"]):
                raise RuntimeError("Session is not manifest-owned")
            sessions.add(session[0]["id"])
            from app.modules.learning.application.persistence import _storage_payload
            storage_candidates[str(aid)] = set()
            pairs = []
            for candidate in (case["x"], case["y"]):
                validated = validator.validate(user, aid, GeneratedActivity.model_validate(candidate)).validated_activity
                if validated is None:
                    raise RuntimeError("Candidate failed existing canonical validation")
                prompt, expected = _storage_payload(validated)
                pairs.append((digest(prompt), digest(expected)))
                storage_candidates[str(aid)].add(digest([prompt, expected]))
            if case is manifest["cases"]["different"] and (
                    pairs[0][0] == pairs[1][0] or pairs[0][1] == pairs[1][1]):
                raise RuntimeError("Different case must distinguish prompt AND expected response")

        for label, case in manifest["cases"].items():
            aid = case["activity_id"]
            release = directory / (label + ".release")
            xhash, yhash = digest(case["x"]), digest(case["y"])
            if label == "different" and xhash == yhash:
                raise RuntimeError("X/Y must differ")
            if label == "same" and xhash != yhash:
                raise RuntimeError("Same-payload case must be identical")
            fault = label if label in {"before", "after"} else "none"
            process, base, ready = start(label + "-A", release, fault)
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(post, base, aid, case["x"])
                if fault == "none":
                    _, second_base, second_ready = start(label + "-B", release)
                    second = pool.submit(post, second_base, aid, case["y"])
                    wait(lambda: ready.exists() and second_ready.exists(), "both API requests entered CAS")
                else:
                    wait(ready.exists, "fault process entered CAS")
                release.touch()
                results = [first.result()]
                if fault == "none":
                    results.append(second.result())
                    assert sorted(r["status"] for r in results) == ["persisted", "reused"]
                    assert execution(base, aid)["activity"] == execution(second_base, aid)["activity"]
                else:
                    process.wait(timeout=20)
                    assert process.returncode == (71 if fault == "before" else 72)
                    assert results[0].get("receipt_lost")
                    row = rows("session_activities", id=aid)[0]
                    assert bool(row["prompt_payload"]) == (fault == "after")
                    committed_hash = digest([row["prompt_payload"], row["expected_response_payload"]])
                    _, resumed, _ = start(label + "-restart", release)
                    retry = post(resumed, aid, case["y"])
                    assert retry["status"] == ("persisted" if fault == "before" else "reused")
                    if fault == "after":
                        resumed_row = rows("session_activities", id=aid)[0]
                        assert digest([resumed_row["prompt_payload"], resumed_row["expected_response_payload"]]) == committed_hash
                    results.append(retry)
            canonical = rows("session_activities", id=aid)
            assert len(canonical) == 1
            row = canonical[0]
            assert digest([row["prompt_payload"], row["expected_response_payload"]]) in storage_candidates[aid]
            report["gates"][label] = {"pass": True, "candidate_x_hash": xhash, "candidate_y_hash": yhash,
                "request_statuses": [r.get("status", "receipt_lost") for r in results]}
            report["audit"][label] = {"activity_id": aid, "session_id": row["session_id"], "row_count": 1,
                "attempt_count": len(rows("attempts", activity_id=aid)),
                "review_materialization_count": len(rows("review_materializations", session_activity_id=aid)),
                "payload_hash": digest(row["prompt_payload"]),
                "expected_response_hash": digest(row["expected_response_payload"]),
                "materialization_versions": {k: v for k, v in row["prompt_payload"]["_materialization"].items() if k != "provenance"}}
        report["verdict"] = "CORE HTTP/PROCESS GATES PASS; supplementary security/Practice/Review gates still required"
    except Exception as exc:
        report["verdict"] = "FAIL"
        report["error_type"] = type(exc).__name__  # No raw exception/response bodies.
        raise
    finally:
        for process in owned:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=20)
        for stream in streams:
            stream.close()
        # Persist redacted audit BEFORE cleanup, including if cleanup later fails.
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        # Audit survives failed gates. Cleanup is a separate, explicitly requested
        # manifest-only operation; do not delete incomplete evidence automatically.
        if args.cleanup:
            if report.get("verdict", "").startswith("CORE HTTP/PROCESS GATES PASS"):
                for sid in sessions:
                    session = rows("learning_sessions", id=sid, user_id=user.id)
                    allowed_ids = {case["activity_id"] for case in manifest["cases"].values()}
                    if any(row["id"] not in allowed_ids for row in rows("session_activities", session_id=sid)):
                        raise RuntimeError("Unexpected activity; cleanup stopped")
                    if any(rows("attempts", activity_id=row["id"]) for row in rows("session_activities", session_id=sid)):
                        raise RuntimeError("Unexpected grading data; cleanup stopped")
                    if session and session[0]["goal"].get("fixture_nonce") == manifest["nonce"]:
                        db.schema("v3").table("learning_sessions").delete().eq("id", sid).eq("user_id", str(user.id)).execute()
                    assert not rows("learning_sessions", id=sid)
                    assert not rows("session_activities", session_id=sid)
                report["cleanup"] = "manifest sessions/activities zero; shared content untouched"
            else:
                report["cleanup"] = "NOT RUN: failed/incomplete audit retained for inspection"
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--authorized-development-6b2d", action="store_true")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cleanup", action="store_true")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int)
    parser.add_argument("--ready")
    parser.add_argument("--release")
    parser.add_argument("--fault", choices=["none", "before", "after"], default="none")
    args = parser.parse_args()
    if not args.authorized_development_6b2d:
        parser.error("Separate 6B-2D owner authorization is required; no hosted action taken")
    if not args.serve and (args.output is None or args.output.exists()):
        parser.error("Supply a new redacted evidence output path")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if args.serve:
        serve(args, manifest)
    else:
        run(args, manifest)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("6B-2D harness stopped: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(1)
