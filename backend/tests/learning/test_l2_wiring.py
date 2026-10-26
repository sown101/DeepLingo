from unittest.mock import Mock

from app.bootstrap.wiring import speaking
from app.modules.learning.application.selected_targets import SelectedTargetCatalog


def test_real_companion_factory_receives_selected_targets_and_jam_still_builds(monkeypatch):
    monkeypatch.setattr(speaking, "_require_database", lambda: Mock())
    for name in ("_language_model", "_pronunciation_assessor", "_ticket_codec",
                 "_speech_synthesizer", "_companion_ticket_codec",
                 "get_companion_memory_service", "get_word_concept_service",
                 "get_looked_up_word_recorder", "_study_regions", "_practice_log"):
        monkeypatch.setattr(speaking, name, lambda *args: None)
    companion = speaking.get_companion_service()
    assert isinstance(companion.target_catalog, SelectedTargetCatalog)
    assert speaking.get_jam_practice_service() is not None
