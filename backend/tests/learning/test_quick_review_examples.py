"""Review cards use sentences a learner can read, and options in the learner's language."""
from types import SimpleNamespace
from uuid import uuid4

from app.modules.content.contracts import ExampleSourceKind as Kind
from app.modules.learning.application.quick_review import _best_examples
from app.modules.learning.domain.quick_review import plain_dictionary_example, usable_distractor_meaning

TEMPEST = ("Knowing I lou'd my bookes, he furnishd me / From mine owne Library, with volumes, that / "
           "I prize aboue my Dukedome.")


def example(kind, text="I read a book."):
    return SimpleNamespace(id=uuid4(), source_kind=kind, language_code="en", text=text)


def test_old_quotations_are_not_plain_examples():
    assert not plain_dictionary_example(TEMPEST)
    assert not plain_dictionary_example("Thou art my friend.")
    assert not plain_dictionary_example("He furni\u017fhd me.")
    assert plain_dictionary_example("I read a book every night.")


def test_a_real_or_written_sentence_comes_before_the_dictionary():
    chosen = _best_examples([example(Kind.DICTIONARY), example(Kind.GENERATED), example(Kind.CORPUS)], "en")
    assert [item.source_kind for item in chosen] == [Kind.CORPUS, Kind.GENERATED, Kind.DICTIONARY]


def test_a_dictionary_quotation_is_left_out_even_when_it_is_the_only_example():
    assert _best_examples([example(Kind.DICTIONARY, TEMPEST)], "en") == []


def test_an_untranslated_english_word_is_not_a_vietnamese_option():
    assert not usable_distractor_meaning("chaff", "vi")
    assert usable_distractor_meaning("Bánh mì mềm", "vi")
    assert usable_distractor_meaning("chaff", "en")
