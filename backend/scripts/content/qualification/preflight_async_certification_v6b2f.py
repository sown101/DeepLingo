"""Read-only broker preflight: no tasks, control messages, workers or fixture writes."""
import hashlib
import json
import time
from urllib.parse import urlsplit

from app.platform.config import settings


def main():
    expected = "a4b1defbdafbde686d5fe876dcd1efa6fb9dffb6404f06c8fded7e9ef80aa4fe"
    if (settings.ENVIRONMENT != "development"
            or urlsplit(settings.SUPABASE_URL).hostname != "sqlcckgdfxyrepqawahn.supabase.co"
            or hashlib.sha256(settings.REDIS_URL.encode()).hexdigest() != expected):
        raise SystemExit("STOP: development project/broker mismatch")
    from redis import Redis
    broker = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2,
                            socket_timeout=2, retry_on_timeout=False)
    started = time.monotonic()
    result = {"project_ref": "sqlcckgdfxyrepqawahn", "environment": "development",
              "broker_sha256": expected, "read_only": True,
              "worker_inspect": "NOT RUN: control publication deferred to live authorization"}
    try:
        result["ping"] = broker.ping()
        result["queued"] = sum(broker.llen(key) for key in broker.scan_iter(match="celery*")
                               if broker.type(key) == b"list")
        result["unacked"] = broker.hlen("unacked")
        result["unacked_index"] = broker.zcard("unacked_index")
        result["status"] = "READ-ONLY BROKER PASS"
    except Exception as exc:
        result.update(status="BLOCKED", error_type=type(exc).__name__)
    finally:
        broker.close()
    result["seconds"] = round(time.monotonic() - started, 3)
    print(json.dumps(result))
    return 0 if result["status"] == "READ-ONLY BROKER PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
