"""Read-only broker inventory for the authorized development cutover."""
import base64
import hashlib
import json
from urllib.parse import urlsplit

from redis import Redis
from app.platform.config import settings
from app.bootstrap.worker import celery_app


def message(raw):
    envelope = json.loads(raw)
    headers = envelope.get("headers", {})
    body = envelope.get("body")
    args = []
    if envelope.get("body_encoding") == "base64" or envelope.get("properties", {}).get("body_encoding") == "base64":
        body = base64.b64decode(body)
    try:
        decoded = json.loads(body)
        args = decoded[0] if isinstance(decoded, list) else []
    except (ValueError, TypeError):
        pass
    task = headers.get("task")
    # No arbitrary task payloads, credentials or learner responses are reported.
    return {"task": task, "id": headers.get("id"),
            "content_uuid_args": args if task in {
                "deeplingo.process_prepared_video_v3", "deeplingo.prepare_video_learning_content",
            } else [], "eta": headers.get("eta")}


def main():
    assert settings.ENVIRONMENT == "development"
    assert urlsplit(settings.SUPABASE_URL).hostname == "sqlcckgdfxyrepqawahn.supabase.co"
    redis = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=5, socket_timeout=5)
    assert redis.ping()
    inspect = celery_app.control.inspect(timeout=3)
    result = {"broker_sha256": hashlib.sha256(settings.REDIS_URL.encode()).hexdigest(),
              "ping": inspect.ping(), "active": inspect.active(),
              "reserved": inspect.reserved(), "scheduled": inspect.scheduled(),
              "queues": [], "unacked": [], "clients": []}
    keys = list(redis.scan_iter(count=100))
    assert len(keys) <= 1000, "Broker inventory exceeded bounded preflight limit"
    for key in keys:
        kind = redis.type(key)
        if kind == b"list":
            count = redis.llen(key)
            assert count <= 500, "Queue too large for bounded message inspection"
            result["queues"].append({"key": key.decode(), "count": count,
                                     "messages": [message(row) for row in redis.lrange(key, 0, 499)]})
        elif kind == b"hash" and key.endswith(b"unacked"):
            count = redis.hlen(key)
            assert count <= 500, "Unacked inventory exceeds bounded preflight"
            for tag, raw in redis.hscan_iter(key, count=100):
                envelope, exchange, routing = json.loads(raw)
                result["unacked"].append({"tag": tag.decode(), "routing_key": routing,
                                          "message": message(json.dumps(envelope))})
    for client in redis.client_list():
        result["clients"].append({k: client.get(k) for k in ("name", "flags", "cmd", "age", "idle")})
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
