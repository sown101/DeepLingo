"""Read-only L2 words explicitly selected from the learner's own L1 targets."""
from __future__ import annotations

from functools import cache
from uuid import UUID

from app.modules.learning.application.learned_items import LearnedItem
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.domain.companion import MAX_ITEMS
from app.modules.learning.domain.speaking import contains_form


class SelectedTargetCatalog:
    def __init__(self, *, targets, concepts, meanings, occurrences, active_ids=None, matching_forms=None):
        self.targets, self.concepts = targets, concepts
        self.meanings, self.occurrences = meanings, occurrences
        self.active_ids = active_ids
        self.matching_forms = matching_forms

    def select(self, user_id: UUID, concept_ids: list[UUID], *, language_code: str,
               support_language_code: str) -> list[LearnedItem]:
        if not 1 <= len(concept_ids) <= MAX_ITEMS or len(set(concept_ids)) != len(concept_ids):
            raise SpeakingPracticeError("invalid_input", "companion_targets_invalid",
                                        "Choose between one and twelve different words.")
        if self.active_ids is not None:
            owned = self.active_ids(user_id, concept_ids, language_code)
        else:
            owned = {UUID(str(row["concept_id"])) for row in self.targets.list_for_user(
                user_id, language_code=language_code) if row.get("status") == "active"}
        if not set(concept_ids) <= owned:
            raise self._unavailable()
        concepts = {concept.id: concept for concept in self.concepts.list_by_ids(concept_ids)
                    if concept.language_code == language_code}
        if set(concepts) != set(concept_ids):
            raise self._unavailable()
        return self._items(user_id, concept_ids, concepts, support_language_code)

    def saved_items(self, user_id: UUID, *, language_code: str, support_language_code: str,
                    utterances: list[str] | None = None, with_meanings: bool = True) -> list[LearnedItem]:
        """Read saved words, including paused ones. Resolve meanings only for forms in the supplied turns."""
        if utterances == []:
            return []
        @cache
        def matches(form: str) -> bool:
            return any(contains_form(text, form, language_code) for text in utterances)

        if utterances is not None and self.matching_forms is not None:
            owned = {UUID(str(row["concept_id"])) for row in self.matching_forms(user_id, language_code)
                     if matches(row["canonical_text"]) or any(matches(form) for form in row["variants"])}
        else:
            owned = {UUID(str(row["concept_id"])) for row in self.targets.list_for_user(
                user_id, language_code=language_code) if row.get("status") in {"active", "suspended"}}
        if not owned:
            return []
        concepts = {concept.id: concept for concept in self.concepts.list_by_ids(list(owned))
                    if concept.language_code == language_code}
        return self._items(
            user_id, [concept_id for concept_id in sorted(owned, key=str) if concept_id in concepts],
            concepts, support_language_code, matches=matches if utterances is not None else None,
            with_meanings=with_meanings,
        )

    def _items(self, user_id: UUID, concept_ids: list[UUID], concepts: dict, support_language_code: str,
               *, matches=None, with_meanings: bool = True):
        occurrences = self.occurrences.sentences_for(
            user_id, concept_ids, support_language_code=support_language_code if with_meanings else None,
        )
        forms = {}
        for concept_id in concept_ids:
            canonical = concepts[concept_id].canonical_text
            occurrence = occurrences.get(concept_id)
            variants = (canonical,)
            if occurrence is not None and occurrence.target_form != canonical:
                variants += (occurrence.target_form,)
            if matches is None or any(matches(form) for form in variants):
                forms[concept_id] = variants
        senses = {}
        if with_meanings:
            for concept_id in forms:
                data = concepts[concept_id].metadata or {}
                if isinstance(data.get("dictionary_sense_id"), str) and data.get("dictionary_entry_id"):
                    try:
                        senses[concept_id] = (UUID(str(data["dictionary_entry_id"])), data["dictionary_sense_id"])
                    except ValueError:
                        continue
        translated = (self.meanings.for_senses(list(senses.values()), support_language_code=support_language_code)
                      if senses else {})
        items = []
        for concept_id, variants in forms.items():
            concept = concepts[concept_id]
            occurrence = occurrences.get(concept_id)
            meaning = translated.get(senses.get(concept_id), {}).get("meaning")
            if with_meanings and not meaning and occurrence is not None:
                meaning = occurrence.meaning
            items.append(LearnedItem(concept_id=str(concept_id), text=concept.canonical_text,
                                     kind=getattr(concept.type, "value", str(concept.type)), meaning=meaning,
                                     source="selected", forms=variants))
        return items

    @staticmethod
    def _unavailable():
        return SpeakingPracticeError("not_found", "companion_targets_unavailable",
                                     "Some selected words are unavailable. Choose your words again.")
