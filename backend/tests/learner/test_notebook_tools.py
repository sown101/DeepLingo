"""The notebook's learner marks, flashcard memory rating, reference data and word speech."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.content.application.word_reference import WordReferenceError, WordReferenceService
from app.modules.content.domain.pinyin import readable_pinyin
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.application.word_speech import WordSpeechService
from app.modules.review.application.flashcard_rating import FlashcardRatingError, FlashcardRatingService
from app.modules.review.domain.models import ReviewGrade


@pytest.mark.parametrize("numbered,expected", [
    ("yin2 hang2", "yínháng"), ("ka3; qia3", "kǎ"), ("ma1 ma5", "māma"), ("nu:3 er2", "nǚér"),
    ("xiu1", "xiū"), ("gou3", "gǒu"), ("lei4", "lèi"), (None, None), ("", None),
])
def test_readable_pinyin(numbered, expected):
    assert readable_pinyin(numbered) == expected


class FakeAdapter:
    def __init__(self):
        self.grades = []

    def apply(self, *, review_state, grade, reviewed_at):
        self.grades.append(grade)
        updated = review_state.model_copy(update={
            "version": review_state.version + 1, "due_at": reviewed_at + timedelta(days=3), "last_reviewed_at": reviewed_at,
        })
        return SimpleNamespace(review_state=updated)


class FakeStore:
    def __init__(self, *, eligible=True, statuses=("applied",)):
        self.eligible, self.statuses, self.commits = eligible, list(statuses), []

    def context(self, user_id, concept_id):
        return {"eligible": self.eligible, "review_state": None}

    def commit(self, user_id, concept_id, transition):
        self.commits.append(transition)
        return self.statuses.pop(0)


@pytest.mark.parametrize("rating,grade", [
    ("not_yet", ReviewGrade.AGAIN), ("unsure", ReviewGrade.HARD), ("remembered", ReviewGrade.GOOD),
])
def test_memory_rating_moves_the_schedule_with_its_own_provenance(rating, grade):
    store, adapter = FakeStore(), FakeAdapter()
    due = FlashcardRatingService(store=store, adapter=adapter).rate(uuid4(), uuid4(), rating)
    assert adapter.grades == [grade]
    assert store.commits[0]["event"]["provenance"] == "flashcard_memory"
    assert store.commits[0]["create"] is True
    assert due > datetime.now(UTC)


def test_memory_rating_recomputes_after_a_conflict():
    store = FakeStore(statuses=("conflict", "applied"))
    FlashcardRatingService(store=store, adapter=FakeAdapter()).rate(uuid4(), uuid4(), "remembered")
    assert len(store.commits) == 2


def test_memory_rating_refuses_a_word_out_of_review():
    with pytest.raises(FlashcardRatingError) as error:
        FlashcardRatingService(store=FakeStore(eligible=False), adapter=FakeAdapter()).rate(uuid4(), uuid4(), "unsure")
    assert error.value.status_code == 409


class FakeDictionary:
    def count_by_level(self, language_code, field, value):
        return 7

    def page_by_level(self, language_code, field, value, *, offset, limit):
        return [{"id": uuid4(), "headword": "银行", "language_code": "zh", "pronunciation": "yin2 hang2",
                 "definitions": [{"text": "bank", "sense_id": "s1", "traditional": "銀行"}]},
                {"id": uuid4(), "headword": "no-sense", "language_code": "zh", "pronunciation": None, "definitions": []}]

    def rows_for_texts(self, language_code, texts):
        return [{"headword": text, "language_code": language_code, "pronunciation": "yin2", "part_of_speech": "",
                 "definitions": [{"text": "to bank (of a river); x", "reading": "yin2", "sense_id": "a"}],
                 "provider_metadata": {"hsk": "HSK2"}} for text in texts]

    def rows_containing(self, language_code, text, *, limit):
        return []


class FakeImages:
    def __init__(self, rows=()):
        self.rows, self.saved = list(rows), []

    def list_for(self, concept_ids):
        return self.rows

    def save(self, row):
        self.saved.append(row)


class FakeSearch:
    def __init__(self):
        self.calls = []

    def search(self, term, *, index):
        self.calls.append((term, index))
        return {"image_url": f"https://img/{index}", "thumbnail_url": None, "title": None, "creator": None,
                "license": "cc0", "source_url": None}


class FakeConcepts:
    def __init__(self, concept):
        self.concept = concept

    def get_by_id(self, concept_id):
        return self.concept if concept_id == self.concept.id else None

    def list_by_ids(self, concept_ids):
        return [self.concept] if self.concept.id in concept_ids else []


def reference(concept=None, images=None, search=None):
    concept = concept or SimpleNamespace(id=uuid4(), language_code="zh", canonical_text="银行")
    return WordReferenceService(dictionary=FakeDictionary(), concepts=FakeConcepts(concept), images=images or FakeImages(),
                                image_search=search), concept


def test_a_set_lists_words_with_a_sense_and_readable_pinyin():
    service, _ = reference()
    detail = service.set_detail("hsk1", offset=0)
    assert [(word.text, word.reading, word.traditional, word.meaning) for word in detail.words] == [("银行", "yínháng", "銀行", "bank")]


def test_an_unknown_set_is_not_found():
    service, _ = reference()
    with pytest.raises(WordReferenceError) as error:
        service.set_detail("hsk99", offset=0)
    assert error.value.status_code == 404


def test_a_picture_is_searched_once_by_the_english_meaning_then_reused():
    images, search = FakeImages(), FakeSearch()
    service, concept = reference(images=images, search=search)
    views = service.images_for([concept.id])
    assert search.calls == [("bank", 0)]
    assert views[0].image_url == "https://img/0"
    images.rows = images.saved
    service.images_for([concept.id])
    assert len(search.calls) == 1


def test_refresh_asks_for_the_next_picture():
    concept = SimpleNamespace(id=uuid4(), language_code="en", canonical_text="harbour")
    images = FakeImages([{"concept_id": concept.id, "image_url": "old", "search_term": "harbour", "result_index": 1}])
    search = FakeSearch()
    service, _ = reference(concept=concept, images=images, search=search)
    views = service.images_for([concept.id], refresh=concept.id)
    assert search.calls == [("harbour", 2)]
    assert views[0].image_url == "https://img/2"


class FakeSynth:
    provider_name = "fake"

    def __init__(self):
        self.calls = 0

    def supports(self, language_code):
        return True

    def synthesize(self, text, *, language_code):
        self.calls += 1
        return SimpleNamespace(audio=b"mp3", mime_type="audio/mpeg", characters=len(text))


def speech(known=True, synth=None):
    return WordSpeechService(dictionary=SimpleNamespace(has_headword=lambda language, text: known),
                             synthesizer=synth, assessor=None, consent=None, activity=None, scores=None)


def test_word_audio_is_synthesised_once():
    synth = FakeSynth()
    service = speech(synth=synth)
    assert service.audio("zh", "银行") == b"mp3"
    assert service.audio("zh", "银行") == b"mp3"
    assert synth.calls == 1


def test_only_dictionary_words_are_read_aloud():
    synth = FakeSynth()
    with pytest.raises(SpeakingPracticeError) as error:
        speech(known=False, synth=synth).audio("en", "anything a client sends")
    assert error.value.code == "word_not_in_dictionary"
    assert synth.calls == 0
