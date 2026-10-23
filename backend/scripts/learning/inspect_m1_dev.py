"""Read-only dev runtime receipt. Uses an already authenticated/pinned SSH tunnel.

No gcloud SSH setup, Docker start/build/update, application import, learner API or provider call.
Only local evidence is written. Raw inspect environment is filtered in memory before publication.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
from datetime import UTC, datetime
from urllib.parse import urlsplit, urlunsplit

SAFE_CONFIG = {
    "ENVIRONMENT", "SUPABASE_URL", "SUPABASE_JWT_VERIFICATION_MODE", "SUPABASE_JWT_AUDIENCE",
    "BACKEND_CORS_ORIGINS", "REDIS_URL", "AI_PROVIDER", "AI_PROVIDER_MODE", "AI_PROVIDER_DEPLOYMENT_CLASS",
    "AI_BASE_URL", "AI_MODEL_NAME", "AI_EXTRACTION_MODEL", "AI_PREPARATION_SUPPORT_LANGUAGE",
    "AI_TRANSCRIPTION_MODEL", "AI_TRANSCRIPTION_TIMEOUT_SECONDS", "AI_PROVIDER_TIMEOUT_SECONDS",
    "CONTENT_TRANSCRIPT_SOURCE", "CONTENT_TRANSCRIPTION_LANGUAGES", "CONTENT_MAX_VIDEO_SECONDS",
    "AI_COST_LEDGER_MODE", "AI_BUDGET_REGION_CAP_USD", "AI_BUDGET_VIDEO_CAP_USD", "AI_COST_PRICES",
    "AZURE_SPEECH_REGION", "SPEAKING_TRANSCRIPTION_MODEL", "SPEAKING_COACH_MODEL", "COMPANION_MODEL",
    "COMPANION_TTS_PROVIDER", "COMPANION_TTS_RATE", "COMPANION_AGENT_TOOLS", "COMPANION_REALTIME_ENABLED",
}
SECRET_NAMES = {"AI_API_KEY", "GEMINI_API_KEY", "AZURE_SPEECH_KEY", "SUPABASE_KEY", "SUPABASE_SERVICE_ROLE_KEY",
                "SUPABASE_JWT_SECRET", "SPEAKING_TICKET_SECRET"}


def safe_value(key, value):
    if key.endswith("URL"):
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if parsed.port:
            host += ":" + str(parsed.port)
        return urlunsplit((parsed.scheme, host, parsed.path, "", ""))
    return value


def redact_inspect(container: dict) -> dict:
    env = dict(item.split("=", 1) for item in container.get("Config", {}).get("Env", []) if "=" in item)
    clean = {k: safe_value(k, env[k]) for k in sorted(SAFE_CONFIG & env.keys())}
    # Same structural fields consumed by the existing smoke's runtime identity checker.
    return {"Id": container["Id"], "Image": container["Image"], "Name": container.get("Name"),
        "Created": container.get("Created"), "State": {k: container.get("State", {}).get(k)
            for k in ("Status", "Running", "StartedAt")},
        "Config": {"Image": container.get("Config", {}).get("Image"),
                   "Env": [k + "=" + v for k, v in clean.items()],
                   "Labels": {k: v for k, v in container.get("Config", {}).get("Labels", {}).items()
                              if k in {"org.opencontainers.image.revision", "org.opencontainers.image.version",
                                       "com.docker.compose.image", "com.docker.compose.config-hash",
                                       "com.docker.compose.project", "com.docker.compose.service",
                                       "com.docker.compose.project.config_files", "com.docker.compose.project.environment_file"}},
                   "WorkingDir": container.get("Config", {}).get("WorkingDir"),
                   "Healthcheck": container.get("Config", {}).get("Healthcheck")},
        "secret_presence_only": {k: bool(env.get(k)) for k in sorted(SECRET_NAMES)},
        "raw_inspect_sha256": hashlib.sha256(json.dumps(container, sort_keys=True).encode()).hexdigest(),
        "redacted": True}


def new_json(path: Path, value) -> None:
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")


def source_reader() -> str:
    """The remote program only reads files and parses literals; it never imports app."""
    return '''import ast,hashlib,json,pathlib
root=pathlib.Path('/app')
files={str(p.relative_to(root)):hashlib.sha256(p.read_bytes().replace(b'\\r\\n',b'\\n')).hexdigest()
       for base in ('app','scripts') for p in sorted((root/base).rglob('*.py')) if '__pycache__' not in p.parts}
for name in ('requirements.lock',):
 p=root/name
 if p.exists(): files[name]=hashlib.sha256(p.read_bytes().replace(b'\\r\\n',b'\\n')).hexdigest()
defaults={}
config=root/'app/platform/config.py'
if config.exists():
 for node in ast.walk(ast.parse(config.read_text())):
  if isinstance(node,ast.AnnAssign) and isinstance(node.target,ast.Name):
   value=node.value
   if isinstance(value,ast.Call):
    value=next((k.value for k in value.keywords if k.arg=='default'),None)
   try: defaults[node.target.id]=ast.literal_eval(value)
   except (ValueError,TypeError): pass
print(json.dumps({'files':files,'literal_defaults':defaults}))'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=22024)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--known-hosts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    ssh = ["ssh", "-p", str(args.port), "-i", str(args.key), "-o", "KexAlgorithms=curve25519-sha256",
        "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile=" + str(args.known_hosts),
        "-o", "HostKeyAlias=gce-deeplingo-vm-dev", "-o", "ConnectTimeout=10", "son1012005@127.0.0.1"]

    def read(command):
        result = subprocess.run([*ssh, shlex.join(command)], capture_output=True, timeout=45)
        if result.returncode:
            raise RuntimeError("Read-only SSH command failed; inspect connectivity, no automatic mutation/retry")
        return result.stdout

    observed = datetime.now(UTC).isoformat()
    runtime = {"observed_at": observed, "target": {"gcp_project": "project-c9cce631-2bba-4b32-a76",
        "zone": "asia-southeast1-c", "vm": "deeplingo-vm", "api_origin": "https://34-143-205-183.sslip.io"},
        "collection": "existing key, pinned local host key, authenticated GCP IAP; read-only commands", "containers": {}}
    for service in ("api", "worker", "beat", "caddy", "redis"):
        raw = json.loads(read(["sudo", "-n", "docker", "inspect", "deeplingo-" + service + "-1"]))
        clean = redact_inspect(raw[0])
        new_json(args.out / (service + "-inspect.redacted.json"), [clean])
        runtime["containers"][service] = clean
    source = json.loads(read(["sudo", "-n", "docker", "exec", "deeplingo-api-1", "python", "-B", "-c", source_reader()]))
    defaults = {k: safe_value(k, str(v)) for k, v in source.pop("literal_defaults").items() if k in SAFE_CONFIG}
    new_json(args.out / "image-source-hashes.json", source)
    runtime["image_literal_defaults_when_env_unset"] = defaults
    runtime["remote_checkout_context_only"] = read(["git", "-C", "/home/son1012005/DeepLingo", "rev-parse", "HEAD"]).decode().strip()
    runtime["remote_checkout_is_not_image_revision"] = True
    new_json(args.out / "runtime.json", runtime)
    print(json.dumps({"out": str(args.out), "observed_at": observed,
        "image": runtime["containers"]["api"]["Image"], "image_source_files": len(source["files"]),
        "cors": next((s for s in runtime["containers"]["api"]["Config"]["Env"] if s.startswith("BACKEND_CORS_ORIGINS=")), None)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
