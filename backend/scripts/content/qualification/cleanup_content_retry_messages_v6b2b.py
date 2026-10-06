"""Drain only exact retry receipts from the recorded failed 6B-2B fixtures.

This is fixture cleanup after the recovery proofs, not an admission/recovery
publisher. No queue purge or global visibility/ack-policy change is made.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from redis import Redis
from app.platform.config import settings
from app.bootstrap.worker import celery_app
from app.platform.supabase import supabase_service
from scripts.content.qualification.inspect_content_cutover_v6b2b import message
from scripts.content.qualification.smoke_content_work_intents_v6b2b import guard


def main():
    guard()
    root = Path("docs/architecture/backend")
    failed = [json.loads((root / f"durable-content-work-intents-live-attempt{i}-v6b2b.json").read_text()) for i in (1, 2)]
    allowed = {e["task_id"]: e["intent_id"] for run in failed for e in run["events"] if e["kind"] == "published"}
    redis = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=5, socket_timeout=5)
    assert not any(redis.llen(k) for k in redis.scan_iter(count=100) if redis.type(k) == b"list")
    candidates = []
    for tag, raw in redis.hgetall("unacked").items():
        envelope, exchange, routing = json.loads(raw)
        summary = message(json.dumps(envelope))
        assert summary["task"] == "deeplingo.prepare_video_learning_content"
        assert summary["id"] in allowed and summary["content_uuid_args"] == [allowed[summary["id"]]]
        assert not supabase_service.schema("v3").table("video_work_intents").select("id").eq("id", allowed[summary["id"]]).execute().data
        candidates.append({"tag": tag.decode(), **summary})
    assert len(candidates) <= 10
    runtime = Path(sys.argv[1])
    assert runtime.is_dir() and (runtime / "fixture.json").is_file()
    log = (runtime / "cleanup-worker.log").open("ab")
    process = None
    try:
        with celery_app.connection_for_write() as connection:
            channel = connection.channel()
            for item in candidates:
                channel.qos.restore_by_tag(item["tag"])
            channel.close()
        process = subprocess.Popen([sys.executable, "-m", "scripts.content.qualification.smoke_content_work_intents_v6b2b",
            "worker", "--config", str(runtime / "fixture.json")], stdout=log, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        expected = {item["id"] for item in candidates}
        deadline = time.monotonic() + 75
        consumed = {}
        while time.monotonic() < deadline:
            file = runtime / "worker-events.jsonl"
            if file.exists():
                for line in file.read_text().splitlines():
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event["kind"] == "task_finished" and event["task_id"] in expected:
                        consumed[event["task_id"]] = event["result"]
            if set(consumed) == expected:
                break
            time.sleep(1)
        assert set(consumed) == expected
        assert all(result["status"] == "not_claimed" for result in consumed.values())
        assert redis.hlen("unacked") == 0 and redis.llen("celery") == 0
        evidence = {"restored_exact_fixture_receipts": candidates, "consumed": consumed,
                    "remaining_unacked": 0, "remaining_queued": 0, "purge": False,
                    "cleanup_worker_pid": process.pid, "global_visibility_policy_changed": False}
        (root / "durable-content-work-intents-broker-cleanup-v6b2b.json").write_text(json.dumps(evidence, indent=2))
        print(json.dumps({"fixture_retry_receipts_drained": len(candidates), "purge": False,
                          "remaining_unacked": 0, "remaining_queued": 0}), flush=True)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=15)
        log.close()


if __name__ == "__main__":
    main()
