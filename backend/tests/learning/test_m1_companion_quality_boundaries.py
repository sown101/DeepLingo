"""Service execution and boundary assertions; fake output is never a pedagogy score."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.modules.learning.domain.companion import CompanionEntry, RegionLine, StudyRegionContext
from scripts.learning.companion_eval.runner import Capture, DiscardMemory, ScriptedTranscriber, run_scenario
from scripts.learning.companion_eval.scenarios import SCENARIOS
from tests.learning.test_companion import USER, ITEM_ID, make_service, turn_output, speech, error_of
from tests.learning.test_companion_region import REGION, SEG_A, region_service, suggestion


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_all_40_scripts_execute_every_line_through_real_service(scenario):
    reply = "Why do you think so?" if scenario.language == "en" else "你为什么这样想？"
    output = turn_output(reply=reply, hint_item_ids=[], used_item_ids=[])
    service = make_service(outputs=[output] * (1 + len(scenario.lines)) + [{"notes": []}])
    service.preferences.get_profile_for_user.return_value = SimpleNamespace(language_code=scenario.language, support_language_code="vi")
    service.videos.get_by_id.side_effect = lambda vid: SimpleNamespace(id=vid, title="synthetic", original_language_code=scenario.language, learning_status="ready")
    service.regions = SimpleNamespace(for_learner=lambda *a: REGION)
    service.transcriber = ScriptedTranscriber()
    service.memory = DiscardMemory()
    with Capture() as capture:
        result = run_scenario(service, USER, scenario, entry=CompanionEntry.VIDEO, library_item_id=ITEM_ID, capture=capture)
    assert len(result.calls) == len(scenario.lines) + 2
    assert all(c.error is None for c in result.calls)
    assert not result.hard_failures
    assert all("<video_part>" in p for p in service.model.prompts[:-1])
    assert all(call["read_mastery"] is False for call in service.catalog.calls)


def test_new_conversation_uses_new_region_and_old_ticket_keeps_its_server_context():
    second = StudyRegionContext(lines=(RegionLine("s1", SEG_A, 90000, 95000, "NEW REGION ONLY"),))
    reader = Mock()
    reader.for_learner.side_effect = [REGION, second]
    service = region_service(reader=reader, outputs=[turn_output()] * 3, texts=["Why?"])
    first = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    new = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    assert "NEW REGION ONLY" not in service.model.prompts[0]
    assert "NEW REGION ONLY" in service.model.prompts[1]
    service.turn(USER, first.session_ticket, speech())
    assert "NEW REGION ONLY" not in service.model.prompts[2]
    assert service.tickets.read(new.session_ticket).region_lines[0].start_ms == 90000


def test_missing_context_and_out_of_region_suggest_tool_do_not_invent_a_source():
    service = region_service(region=None, outputs=[turn_output(suggest_practice=suggestion())])
    service.transcripts.list_for_video.return_value = []
    view = service.start(USER, CompanionEntry.VIDEO, ITEM_ID)
    assert view.practice_suggestion is None
    assert "<video_part>" not in service.model.prompts[0]
    assert "<excerpt>" not in service.model.prompts[0]


def test_region_failure_never_calls_provider_or_changes_context():
    reader = Mock()
    reader.for_learner.side_effect = RuntimeError("unavailable")
    service = region_service(reader=reader)
    assert error_of(lambda: service.start(USER, CompanionEntry.VIDEO, ITEM_ID)) == ("unavailable", "companion_region_unavailable")
    assert service.model.prompts == []
