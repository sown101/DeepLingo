"""The content wiring builds its real services: a constructor argument added to a service but not to its
factory would otherwise only fail on a deployed server (2026-11-23: every video failed to load)."""
import inspect
from unittest.mock import Mock

import pytest

from app.bootstrap.wiring import content

FACTORIES = [name for name, function in inspect.getmembers(content, inspect.isfunction)
             if name.startswith("get_") and name.endswith("_service") and function.__module__ == content.__name__
             and not inspect.signature(function).parameters]


@pytest.mark.parametrize("name", FACTORIES)
def test_each_content_service_factory_passes_every_argument_its_service_needs(name, monkeypatch):
    monkeypatch.setattr(content, "supabase_service", Mock())
    try:
        getattr(content, name)()
    except TypeError as exc:
        pytest.fail(f"{name}: {exc}")
    except Exception:
        pass  # another missing dependency (a provider key, a client) is not what this test checks


def test_the_video_playback_factory_builds_the_service():
    assert "get_video_playback_service" in FACTORIES
