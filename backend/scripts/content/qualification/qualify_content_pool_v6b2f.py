"""Authorized development P1/P2 gate. No production/schema/pool changes.

Uses real Content tasks with fixture-only indefinitely blocking source calls.
Default time limits remain unchanged: published proof messages request 5/10s.
Thread starvation FAIL stops further certification; cleanup is not recovery proof.
"""
import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[3]
BROKER = "a4b1defbdafbde686d5fe876dcd1efa6fb9dffb6404f06c8fded7e9ef80aa4fe"


def guard(authorized, config=None):
    if not authorized:
        raise RuntimeError("Explicit 6B-2F development authorization required")
    from app.platform.config import settings
    if (settings.ENVIRONMENT != "development"
            or urlsplit(settings.SUPABASE_URL).hostname != "sqlcckgdfxyrepqawahn.supabase.co"
            or hashlib.sha256(settings.REDIS_URL.encode()).hexdigest() != BROKER):
        raise RuntimeError("Development project/broker mismatch")
    if config is not None and (config.get("round") != "6B-2F"
                              or config.get("project_ref") != "sqlcckgdfxyrepqawahn"):
        raise RuntimeError("Round-specific manifest required")


def source_hash():
    digest = hashlib.sha256()
    for path in sorted((ROOT / "app").rglob("*.py")):
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(path.read_bytes())
    digest.update(Path(__file__).read_bytes())
    return digest.hexdigest()


def actor(mode, config_path):
    config = json.loads(config_path.read_text())
    guard(True, config)
    if source_hash() != config["source_sha256"]:
        raise RuntimeError("Source drift")
    import scripts.content.qualification.smoke_content_retry_v6b2e as base
    base.RUN, base.DIRECTORY, base.ROLE = config, config_path.parent, mode
    base.guard()
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    base.event("actor_started", source_sha256=source_hash(), mode=mode,
               soft_default=celery_app.conf.task_soft_time_limit,
               hard_default=celery_app.conf.task_time_limit)
    if mode == "api":
        import uvicorn
        from app.main import app
        uvicorn.run(app, host="127.0.0.1", port=config["api_port"], log_level="warning")
        return
    if mode == "worker":
        base.install()  # current real repositories, per-thread clients, fixture providers
        from app.modules.content.worker import tasks as worker
        original = worker.build_content_ingestion_service

        def build(client, *, claim):
            service = original(client, claim=claim)
            if base.case_for(claim.video_id) in {"hang_a", "hang_b"} and claim.epoch == 1:
                class BlockingSource:
                    def get_original_transcript(self, external_video_id, language_code):
                        base.event("slot_blocked", case=base.case_for(claim.video_id),
                                   intent_id=str(claim.intent_id), epoch=claim.epoch)
                        threading.Event().wait()  # never automatically released; owned process cleanup only
                service.transcript_provider = BlockingSource()
            return service

        worker.build_content_ingestion_service = build
        celery_app.worker_main(["worker", "--pool=threads", "--concurrency=2",
                                "--prefetch-multiplier=1", "--hostname=v6b2f-pool@%h",
                                "--loglevel=WARNING"])
    else:
        from celery.signals import after_task_publish
        @after_task_publish.connect(weak=False)
        def published(headers=None, **kwargs):
            base.event("beat_published", task=headers.get("task"), task_id=headers.get("id"))
        celery_app.Beat(loglevel="WARNING", schedule=str(config_path.parent / "beat-schedule")).run()


def proof(output):
    from redis import Redis
    import httpx
    from app.platform.config import settings
    from app.bootstrap.worker import celery_app
    from app.platform.supabase import supabase_service as db
    from app.modules.content.infrastructure.repositories.video_work_intents import (
        VideoWorkIntentRepository,
    )
    from app.modules.content.worker.dispatch import ContentWorkDispatcher
    from scripts.content.qualification.inspect_content_cutover_v6b2b import message
    runtime = Path(tempfile.mkdtemp(prefix="deeplingo-v6b2f-pool-"))
    nonce = secrets.token_hex(8)
    run = {"round": "6B-2F", "project_ref": "sqlcckgdfxyrepqawahn", "nonce": nonce,
           "source_sha256": source_hash(), "api_port": 18325,
           "word": "pooltoken" + "".join(chr(97 + int(c, 16)) for c in nonce),
           "videos": {case: {"id": str(uuid4()), "external_id": "f" + secrets.token_hex(5)}
                      for case in ["hang_a", "healthy", "hang_b", "due"]}}
    path = runtime / "fixture.json"
    path.write_text(json.dumps(run))  # owned journal before any mutation
    evidence = {"project_ref": run["project_ref"], "round": "6B-2F", "run": nonce,
                "source_sha256": run["source_sha256"], "runtime_directory": str(runtime),
                "processes": [], "gates": {}, "audits": {}, "verdict": "BLOCKED"}
    processes, streams, receipts = {}, [], []
    user, token = None, None
    email = f"deeplingo.v6b2f.{nonce}@example.invalid"
    broker = Redis.from_url(settings.REDIS_URL, socket_timeout=3, socket_connect_timeout=3,
                            retry_on_timeout=False)
    repo = VideoWorkIntentRepository(db)
    def table(name): return db.schema("v3").table(name)
    def rows(name, **filters):
        query = table(name).select("*")
        for key, value in filters.items(): query = query.eq(key, str(value))
        return query.execute().data or []
    def events():
        return sorted([json.loads(line) for p in runtime.glob("*-events.jsonl")
                       for line in p.read_text().splitlines()], key=lambda e: e["at"])
    def checkpoint():
        evidence["events"] = events()
        output.write_text(json.dumps(evidence, indent=2))
    def audit(case):
        identity = run["videos"][case]["id"]
        intents = []
        for row in rows("video_work_intents", video_id=identity):
            value = dict(row)
            raw = value.pop("claim_token", None)
            value["token_fingerprint"] = hashlib.sha256(str(raw).encode()).hexdigest()[:16] if raw else None
            intents.append(value)
        video = rows("videos", id=identity)
        return {"at": datetime.now(UTC).isoformat(), "video_id": identity, "intents": intents,
                "product": {k: video[0][k] for k in ["processing_status", "learning_status"]} if video else None,
                "transcripts": len(rows("video_transcripts", video_id=identity)),
                "objects": len(rows("learning_objects", video_id=identity))}
    def start(mode):
        stream = (runtime / f"{mode}.log").open("ab"); streams.append(stream)
        env = {**os.environ, "CONTENT_WORK_SHORT_LEASE_PROOF": "true", "CONTENT_WORK_LEASE_SECONDS": "15"}
        process = subprocess.Popen([sys.executable, "-m", "scripts.content.qualification.qualify_content_pool_v6b2f", mode,
            "--authorized-development-6b2f", "--config", str(path)], cwd=ROOT, env=env,
            stdout=stream, stderr=stream, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        processes[mode] = process
        evidence["processes"].append({"mode": mode, "pid": process.pid})
    def wait(predicate, label, timeout=300):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = predicate()
            if value: return value
            time.sleep(2)
        raise RuntimeError("Proof deadline: " + label)
    def inspect():
        connection = celery_app.connection_for_write(connect_timeout=2, transport_options={
            "socket_timeout": 2, "socket_connect_timeout": 2, "max_retries": 0, "retry_on_timeout": False})
        return connection, celery_app.control.inspect(timeout=3, connection=connection)
    def admit(case, publish=True, limits=False):
        admitted = repo.admit(user_id=UUID(user), video_id=UUID(run["videos"][case]["id"]), action="import")
        identity = admitted.intent_id
        evidence["audits"][case + "_admitted"] = audit(case); checkpoint()
        if publish:
            if limits:
                from app.modules.content.worker.tasks import process_prepared_video_v3
                with celery_app.connection_for_write(connect_timeout=2, transport_options={
                    "socket_timeout": 2, "socket_connect_timeout": 2, "max_retries": 0,
                    "retry_on_timeout": False}) as connection:
                    receipt = process_prepared_video_v3.apply_async(args=[str(identity)],
                        connection=connection, retry=False, soft_time_limit=5, time_limit=10)
                receipts.append(receipt.id)
                repo.record_dispatch(identity, accepted=True)
            else: ContentWorkDispatcher(repo).dispatch(identity)
        return identity
    try:
        assert broker.ping()
        assert not table("video_work_intents").select("id").execute().data
        keys = list(broker.scan_iter(count=100)); assert len(keys) <= 1000
        assert not any(broker.llen(k) for k in keys if broker.type(k) == b"list")
        assert broker.hlen("unacked") == broker.zcard("unacked_index") == 0
        connection, check = inspect()
        with connection:
            pre = {"ping": check.ping(), "active": check.active(), "reserved": check.reserved(), "scheduled": check.scheduled()}
        assert not any(pre.values()), "Unknown existing workers: STOP"
        evidence["preflight_broker"] = pre
        checkpoint()
        start("worker"); start("api")
        connection, check = inspect()
        with connection:
            stats = wait(check.stats, "worker startup", 45)
            assert len(stats) == 1 and next(iter(stats)).startswith("v6b2f-pool@")
            state = next(iter(stats.values()))
            assert state["pool"]["max-concurrency"] == 2 and state["prefetch_count"] == 2
            assert "thread" in state["pool"]["implementation"].lower()
            queues = check.active_queues()
            assert [q["name"] for q in next(iter(queues.values()))] == ["celery"]
            evidence["actual_runtime"] = {"node": next(iter(stats)), "pool": state["pool"],
                "prefetch_count": state["prefetch_count"], "queues": queues,
                "limits_default": [1800, 1500], "proof_message_limits": [10, 5]}
        def health():
            try: return httpx.get("http://127.0.0.1:18325/health", timeout=2).status_code == 200
            except httpx.HTTPError: return False
        wait(health, "API startup", 30)
        password = secrets.token_hex(24)
        created = db.auth.admin.create_user({"email": email, "password": password, "email_confirm": True})
        user = str(created.user.id); run["user_id"] = user; path.write_text(json.dumps(run)); checkpoint()
        signed = httpx.post(settings.SUPABASE_URL + "/auth/v1/token?grant_type=password",
            headers={"apikey": settings.SUPABASE_KEY}, json={"email": email, "password": password}, timeout=30)
        assert signed.status_code == 200
        token = signed.json()["access_token"]
        initialized = httpx.post("http://127.0.0.1:18325/api/v1/v3/learner/me/initialize",
            headers={"Authorization": "Bearer " + token},
            json={"language_codes": ["en"], "create_profile": True}, timeout=30)
        assert initialized.status_code == 200
        for case, fixture in run["videos"].items():
            table("videos").insert({"id": fixture["id"], "source": "youtube", "external_video_id": fixture["external_id"],
                "original_language_code": "en", "title": "Disposable 6B-2F " + case,
                "metadata": {"fixture_run": nonce, "fixture_round": "6B-2F"}}).execute()
        admit("hang_a", limits=True)
        wait(lambda: any(e["kind"] == "slot_blocked" and e["case"] == "hang_a" for e in events()), "P1 block")
        evidence["audits"]["p1_block"] = audit("hang_a"); checkpoint()
        start("beat")
        admit("healthy")
        wait(lambda: audit("healthy")["product"]["learning_status"] == "ready", "healthy with one hung slot")
        wait(lambda: audit("hang_a")["product"]["learning_status"] == "ready", "P1 actual expiry recovery")
        assert not any(e["kind"] == "task_finished" and e.get("task_id") == receipts[0] for e in events())
        evidence["gates"]["P1"] = "PASS: healthy + automatic lease recovery execute on remaining slot"
        evidence["audits"]["p1_recovered"] = audit("hang_a"); checkpoint()
        admit("hang_b", limits=True)
        wait(lambda: any(e["kind"] == "slot_blocked" and e["case"] == "hang_b" for e in events()), "P2 block")
        due_id = admit("due", publish=False)
        evidence["audits"]["p2_before"] = {case: audit(case) for case in run["videos"]}; checkpoint()
        before = len([e for e in events() if e["kind"] == "beat_published"])
        wait(lambda: len([e for e in events() if e["kind"] == "beat_published"]) >= before + 2,
             "P2 two real Beat publications", 145)
        connection, check = inspect()
        with connection:
            active, reserved, scheduled = check.active(), check.reserved(), check.scheduled()
        evidence["p2_runtime"] = {"active": active, "reserved": reserved, "scheduled": scheduled,
            "queued": sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k) == b"list")}
        state = audit("due")
        assert state["intents"][0]["id"] == str(due_id) and state["intents"][0]["claim_epoch"] == 0
        assert state["intents"][0]["state"] == "pending"
        assert len(next(iter(active.values()))) == 2
        assert processes["worker"].poll() is None
        evidence["audits"]["p2_after"] = {case: audit(case) for case in run["videos"]}
        evidence["gates"]["P2"] = "FAIL: all slots hang beyond message hard limit; Beat queued, no recovery execution"
        evidence["release_blocker"] = "CONFIRMED: supported threads pool has no automatic all-slot recovery"
        checkpoint()
    except Exception as exc:
        evidence["failure_type"] = type(exc).__name__
        import traceback
        evidence["failure_frames"] = [{"function": f.name, "line": f.lineno} for f in traceback.extract_tb(exc.__traceback__)]
        checkpoint()
        raise
    finally:
        # Freeze failure evidence, stop only owned handles, then manifest-only cleanup.
        for mode in ["beat", "api", "worker"]:
            process = processes.get(mode)
            # Windows venv launchers can have a distinct actual actor PID. Kill
            # only a recorded actor whose parent and command still match this
            # owned Popen handle/config; never use a broad process-name kill.
            actor_ids = {e["pid"] for e in events() if e["kind"] == "actor_started"
                         and e.get("mode") == mode and e.get("source_sha256") == run["source_sha256"]}
            if process and os.name == "nt":
                for identity in actor_ids - {process.pid}:
                    config_literal = str(path).replace("'", "''")
                    stop_command = (
                        f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId={int(identity)}'; "
                        f"if ($p) {{ if ($p.ParentProcessId -ne {process.pid} -or "
                        f"-not $p.CommandLine.Contains('{config_literal}')) "
                        "{ throw 'Owned actor ancestry mismatch' }; "
                        f"Stop-Process -Id {int(identity)} -Force }}")
                    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", stop_command],
                                   check=True, capture_output=True, timeout=20)
            if actor_ids:
                evidence.setdefault("actual_actor_pids_stopped", []).extend(sorted(actor_ids))
            if process and process.poll() is None: process.terminate(); process.wait(timeout=20)
        evidence["events"] = events()
        evidence["audit_before_cleanup"] = {case: audit(case) for case, f in run["videos"].items() if rows("videos", id=f["id"])}
        checkpoint()
        concepts = set()
        for fixture in run["videos"].values():
            existing = rows("videos", id=fixture["id"])
            if not existing: continue
            assert existing[0]["metadata"].get("fixture_run") == nonce
            assert all(r["user_id"] == user for r in rows("learner_videos", video_id=fixture["id"]))
            concepts.update(r["concept_id"] for r in rows("learning_objects", video_id=fixture["id"]))
            table("learning_objects").delete().eq("video_id", fixture["id"]).execute()
            table("videos").delete().eq("id", fixture["id"]).execute()
        for identity in concepts:
            assert not rows("learning_objects", concept_id=identity)
            assert rows("concepts", id=identity)[0]["normalized_text"] == run["word"]
            table("concepts").delete().eq("id", identity).execute()
        if user is None:
            matches = [u for u in db.auth.admin.list_users() if u.email == email]
            assert len(matches) <= 1
            user = str(matches[0].id) if matches else None
        if token:
            revoked = httpx.post(settings.SUPABASE_URL + "/auth/v1/logout?scope=global",
                headers={"apikey": settings.SUPABASE_KEY, "Authorization": "Bearer " + token}, timeout=30)
            assert revoked.status_code in {200, 204}
        if user:
            assert db.auth.admin.get_user_by_id(user).user.email == email
            db.auth.admin.delete_user(user)
        assert not any(rows("videos", id=f["id"]) or rows("video_work_intents", video_id=f["id"]) for f in run["videos"].values())
        owned_tasks = set(receipts) | {e["task_id"] for e in evidence["events"] if e["kind"] in {"published", "beat_published", "task_started"} and e.get("task_id")}
        removed = []
        for key in broker.scan_iter():
            kind = broker.type(key)
            if kind == b"list":
                assert broker.llen(key) <= 500
                for raw in broker.lrange(key, 0, 499):
                    if message(raw)["id"] in owned_tasks:
                        removed.append({"task_id": message(raw)["id"], "count": broker.lrem(key, 1, raw)})
            elif kind == b"hash" and key == b"unacked":
                for tag, raw in broker.hgetall(key).items():
                    envelope, _, _ = json.loads(raw)
                    if envelope.get("headers", {}).get("id") in owned_tasks:
                        assert broker.hget(key, tag) == raw
                        broker.hdel(key, tag); broker.zrem("unacked_index", tag)
                        removed.append({"task_id": envelope["headers"]["id"], "unacked_removed": True})
        evidence["cleanup"] = {"db_residue": 0, "user_id": user, "removed_receipts": removed,
            "queued": sum(broker.llen(k) for k in broker.scan_iter() if broker.type(k) == b"list"),
            "unacked": broker.hlen("unacked"), "unacked_index": broker.zcard("unacked_index"),
            "only_owned_processes_stopped": True, "no_queue_purge": True}
        checkpoint()
        for stream in streams: stream.close()
        broker.close()
        print(json.dumps({"verdict": evidence["verdict"], "gates": evidence["gates"],
                          "evidence": str(output), "cleanup": evidence["cleanup"]}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["proof", "worker", "beat", "api"])
    parser.add_argument("--authorized-development-6b2f", action="store_true")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/architecture/backend/content-pool-live-v6b2f.json")
    args = parser.parse_args()
    guard(args.authorized_development_6b2f)
    if args.mode == "proof": proof(args.output)
    else: actor(args.mode, args.config)


if __name__ == "__main__": main()
