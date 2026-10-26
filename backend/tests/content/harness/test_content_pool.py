"""Local safety guards only; live starvation is separate evidence."""
import subprocess
import sys

import pytest

from scripts.content.qualification.qualify_content_pool_v6b2f import guard, source_hash


def test_live_authorization_required_before_configuration():
    with pytest.raises(RuntimeError, match="Explicit 6B-2F"):
        guard(False)


def test_cli_without_authorization_cannot_provision():
    result = subprocess.run([sys.executable, "-m", "scripts.content.qualification.qualify_content_pool_v6b2f", "proof"],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "Explicit 6B-2F" in result.stderr


def test_source_fingerprint_is_stable_and_nonsecret():
    value = source_hash()
    assert len(value) == 64 and value == source_hash()


def test_wrong_round_manifest_rejected(monkeypatch):
    from app.platform.config import settings
    from scripts.content.qualification.qualify_content_pool_v6b2f import BROKER
    import scripts.content.qualification.qualify_content_pool_v6b2f as module
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://sqlcckgdfxyrepqawahn.supabase.co")
    monkeypatch.setattr(module.hashlib, "sha256", lambda raw: type("Hash", (), {"hexdigest": lambda self: BROKER})())
    with pytest.raises(RuntimeError, match="Round-specific"):
        guard(True, {"round": "6B-2E", "project_ref": "sqlcckgdfxyrepqawahn"})
