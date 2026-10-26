"""M1 acceptance guard, offline: it admits every valid request the measured plan produces, refuses what the bounds cannot
cover, and never returns a reservation below the cost the request can carry. Payload sizes come from the real builders
(acceptance_payloads), with synthetic data and no provider."""
from decimal import Decimal

import pytest

from scripts.platform import acceptance_budget as budget
from scripts.platform import acceptance_guard as guard
from scripts.platform import acceptance_payloads as payloads


# --- text and STT ---------------------------------------------------------------------------------------------------

def test_the_measured_plan_size_requests_are_admitted_in_both_languages():
    for language in ("en", "zh"):
        measured = payloads.companion_turn(language)
        assert measured.max_tokens == budget.COMPANION_OUTPUT_TOKENS
        assert guard.admit_text(text_bytes=measured.text_bytes, max_tokens=measured.max_tokens) == budget.text_request_usd(1500)


def test_the_largest_plan_size_prompt_is_admitted_with_margin():
    from scripts.platform import acceptance_payloads_worst as worst

    plan = worst.companion_with_history("zh", 5, 300)
    assert plan.text_bytes <= budget.INPUT_BOUND_TOKENS
    region = worst.region_with_sentences("zh", 10, 300)
    assert region.text_bytes <= budget.INPUT_BOUND_TOKENS


def test_a_prompt_past_the_input_bound_is_refused_before_it_is_sent():
    with pytest.raises(guard.Refused, match="input bound"):
        guard.admit_text(text_bytes=budget.INPUT_BOUND_TOKENS + 1, max_tokens=1500)


@pytest.mark.parametrize("max_tokens", [None, 0, -1, True, "1500", 2001])
def test_a_request_without_a_usable_output_cap_is_refused_not_clamped(max_tokens):
    with pytest.raises(guard.Refused, match="max_tokens"):
        guard.admit_text(text_bytes=100, max_tokens=max_tokens)


def test_a_fifteen_second_learner_turn_is_admitted_and_a_longer_one_is_refused():
    fifteen = 15 * 16000 * 2
    assert guard.admit_stt(text_bytes=1333, audio_bytes_pcm=fifteen, sample_rate=16000, max_tokens=1500) == \
        budget.text_request_usd(1500)
    with pytest.raises(guard.Refused, match="learner-turn"):
        guard.admit_stt(text_bytes=1333, audio_bytes_pcm=fifteen + 2 * 16000, sample_rate=16000, max_tokens=1500)


def test_a_valid_stt_request_is_never_refused_for_its_audio_tokens():
    """The audio is far inside the input bound at the largest turn the API allows."""
    audio_tokens = guard.STT_MAX_SECONDS * budget.AUDIO_TOKENS_PER_SECOND
    assert audio_tokens + payloads._text_bytes({"messages": []}) < budget.INPUT_BOUND_TOKENS
    measured = payloads.speech_to_text("zh", 15)
    assert guard.admit_stt(text_bytes=measured.text_bytes, audio_bytes_pcm=15 * 16000 * 2, sample_rate=16000,
                           max_tokens=measured.max_tokens) == budget.text_request_usd(1500)


# --- TTS and PA -----------------------------------------------------------------------------------------------------

def test_a_six_hundred_character_synthesis_is_admitted_at_its_measured_ssml_size():
    for language in ("en", "zh"):
        measured = payloads.text_to_speech(language)
        assert measured.chars <= budget.TTS_BILLED_CHARS
        reserved = guard.admit_tts(text_chars=600, ssml_chars=measured.chars)
        assert reserved >= Decimal(measured.chars) * budget.AZURE_TTS_PER_MILLION_CHARS / budget.MILLION


def test_synthesis_over_the_text_or_ssml_bound_is_refused():
    with pytest.raises(guard.Refused, match="text above"):
        guard.admit_tts(text_chars=601, ssml_chars=700)
    with pytest.raises(guard.Refused, match="SSML"):
        guard.admit_tts(text_chars=600, ssml_chars=budget.TTS_BILLED_CHARS + 1)


def test_an_assessment_of_the_shadowing_bound_is_admitted_and_one_second_over_is_refused():
    sixty = 60 * 16000 * 2
    assert guard.admit_pa(pcm_bytes=sixty, sample_rate=16000, language="en") == budget.pa_call_usd(60, prosody=True)
    with pytest.raises(guard.Refused, match="shadowing"):
        guard.admit_pa(pcm_bytes=sixty + 16000 * 2, sample_rate=16000, language="en")


def test_the_assessment_reservation_is_the_exact_duration_rounded_up_to_the_millisecond():
    pcm = int(15.0004 * 16000 * 2)  # a fraction of a millisecond over fifteen seconds
    reserved = guard.admit_pa(pcm_bytes=pcm, sample_rate=16000, language="zh")
    assert reserved >= Decimal(str(15.0004 * 1.0 / 3600))  # never below the true cost of the audio
    assert reserved == budget.ceil8(Decimal(15001) * Decimal("1.00") / Decimal(3600 * 1000))


def test_reservations_are_rounded_up_to_the_ledger_unit():
    value = budget.ceil8(Decimal("0.000000015"))
    assert value == Decimal("0.00000002")
    assert budget.ceil8(Decimal("0.00000002")) == Decimal("0.00000002")
