"""Read-only collector security; no SSH/cloud/API calls."""
import json

from scripts.learning.inspect_m1_dev import redact_inspect, safe_value, source_reader


def test_inspect_evidence_keeps_identity_and_config_but_only_credential_presence():
    evidence = redact_inspect({"Id": "container", "Image": "sha256:actual",
        "Config": {"Image": "backend:rev22", "Env": ["ENVIRONMENT=development", "GEMINI_API_KEY=secret-value",
            "SUPABASE_SERVICE_ROLE_KEY=private-key", "UNKNOWN_SETTING=private", "AI_MODEL_NAME=task-model"],
            "Labels": {"org.opencontainers.image.revision": "deployed", "secret_label": "hidden-label"}}})
    assert evidence["Image"] == "sha256:actual"
    assert evidence["secret_presence_only"]["GEMINI_API_KEY"] is True
    assert "AI_MODEL_NAME=task-model" in evidence["Config"]["Env"]
    encoded = json.dumps(evidence)
    for secret in ("secret-value", "private-key", "hidden-label", "UNKNOWN_SETTING"):
        assert secret not in encoded


def test_endpoint_receipt_drops_url_credentials_and_queries():
    assert safe_value("AI_BASE_URL", "https://user:password@api.invalid/v1?key=secret") == "https://api.invalid/v1"
    assert safe_value("REDIS_URL", "redis://user:secret@redis:6379/0") == "redis://redis:6379/0"


def test_remote_source_reader_is_read_only_and_does_not_import_application():
    code = source_reader()
    compile(code, "<read-only source reader>", "exec")
    assert "import app" not in code and "from app" not in code
    assert "write_text" not in code and "write_bytes" not in code
