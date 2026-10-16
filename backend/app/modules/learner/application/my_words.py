"""My words: the learner's saved and known words (ADR-020).

Saving is a learner request stored in `saved_concepts`; the Concept is always resolved by
the content module from a trusted lookup, a dictionary sense or an owned occurrence. Known
words come only from a passed quick check (`v3.mark_concept_known`). Nothing here changes
mastery, skills or review; the view only reads them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.content.contracts import Concept
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.ports import ConceptListReader, LanguagePreferenceStore
from app.modules.learner.domain.concept_lists import ConceptList, KnownWord, SavedWord, SaveSource
from app.modules.learner.domain.models import ConceptMastery


class MyWordsError(ValueError):
    def __init__(self, message: str, *, status_code: int, code: str):
        self.status_code = status_code
        self.code = code
        super().__init__(message)


class SaveFromLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["lookup"]
    library_item_id: UUID
    segment_id: UUID
    start_codepoint: int = Field(ge=0)
    end_codepoint: int = Field(gt=0)
    sense_id: str | None = Field(default=None, max_length=80)


class SaveFromDictionary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["dictionary"]
    language_code: str = Field(min_length=2, max_length=16)
    entry_id: UUID
    sense_id: str = Field(min_length=1, max_length=80)


class SaveFromOccurrence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["occurrence"]
    library_item_id: UUID
    learning_object_id: UUID


SaveWordRequest = Annotated[SaveFromLookup | SaveFromDictionary | SaveFromOccurrence,
                            Field(discriminator="source")]


class MyWordView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_id: UUID
    language_code: str
    text: str
    kind: str
    gloss: str | None
    list: ConceptList
    saved: bool
    save_source: SaveSource | None
    added_at: datetime | None
    mastery_state: str | None
    mastery_overall: float | None
    next_review_at: datetime | None


class MyWordsView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    words: list[MyWordView]


class WordConceptResolver(Protocol):
    def from_lookup(self, user, library_item_id: UUID, *, segment_id: UUID, start_codepoint: int,
                    end_codepoint: int, sense_id: str | None) -> Concept: ...
    def from_dictionary(self, *, language_code: str, entry_id: UUID, sense_id: str) -> Concept: ...
    def from_occurrence(self, user, library_item_id: UUID, learning_object_id: UUID) -> Concept: ...


class SavedConceptStore(Protocol):
    def list_for_user(self, user_id: UUID) -> list[dict]: ...
    def save(self, user_id: UUID, *, concept_id: UUID, save_source: str,
             source_learning_object_id: UUID | None = None) -> dict: ...
    def remove(self, user_id: UUID, *, concept_id: UUID) -> bool: ...


class KnownConceptStore(Protocol):
    def list_for_user(self, user_id: UUID) -> list[KnownWord]: ...
    def concept_ids_for(self, user_id: UUID, concept_ids: list[UUID]) -> set[UUID]: ...
    def remove(self, user_id: UUID, *, concept_id: UUID) -> bool: ...


class MasteryForConcepts(Protocol):
    def list_for_user_concepts(self, *, user_id: UUID, concept_ids: list[UUID]) -> list[ConceptMastery]: ...


class NextReviewReader(Protocol):
    def next_due_by_concept(self, *, user_id: UUID, concept_ids: list[UUID]) -> dict[UUID, datetime]: ...


class MyWordsService:
    def __init__(self, *, saved: SavedConceptStore, known: KnownConceptStore, resolver: WordConceptResolver,
                 concepts: ConceptListReader, mastery: MasteryForConcepts, reviews: NextReviewReader,
                 preferences: LanguagePreferenceStore):
        self.saved = saved
        self.known = known
        self.resolver = resolver
        self.concepts = concepts
        self.mastery = mastery
        self.reviews = reviews
        self.preferences = preferences

    def save(self, user: CurrentUser, request: SaveFromLookup | SaveFromDictionary | SaveFromOccurrence) -> MyWordView:
        try:
            return self._save(user, request)
        except MyWordsError:
            raise
        except ValueError as exc:
            # Content's request errors (not found, sense not offered) keep their status and code.
            status_code, code = getattr(exc, "status_code", None), getattr(exc, "code", None)
            if isinstance(status_code, int) and isinstance(code, str):
                raise MyWordsError(str(exc), status_code=status_code, code=code) from exc
            raise

    def _save(self, user: CurrentUser, request) -> MyWordView:
        occurrence = None
        if isinstance(request, SaveFromLookup):
            concept = self.resolver.from_lookup(
                user, request.library_item_id, segment_id=request.segment_id,
                start_codepoint=request.start_codepoint, end_codepoint=request.end_codepoint,
                sense_id=request.sense_id,
            )
            source = SaveSource.LOOKUP
        elif isinstance(request, SaveFromDictionary):
            language = request.language_code.strip().casefold()
            if self.preferences.get_by_language_for_user(user_id=user.id, language_code=language) is None:
                raise MyWordsError("You are not learning this language.", status_code=422,
                                   code="language_not_learned")
            concept = self.resolver.from_dictionary(language_code=language, entry_id=request.entry_id,
                                                    sense_id=request.sense_id)
            source = SaveSource.MANUAL
        else:
            concept = self.resolver.from_occurrence(user, request.library_item_id, request.learning_object_id)
            source, occurrence = SaveSource.OCCURRENCE, request.learning_object_id
        if concept.id is None:
            raise MyWordsError("This word cannot be saved right now.", status_code=503, code="word_unavailable")
        saved = SavedWord(**self.saved.save(user.id, concept_id=concept.id, save_source=source.value,
                                            source_learning_object_id=occurrence))
        known = self.known.concept_ids_for(user.id, [concept.id])
        return self._views([saved], [], {concept.id: concept}, user, known_ids=known)[0]

    def remove(self, user: CurrentUser, concept_id: UUID) -> None:
        """Removes the word from My words; a known word is offered in practice again."""
        removed_saved = self.saved.remove(user.id, concept_id=concept_id)
        removed_known = self.known.remove(user.id, concept_id=concept_id)
        if not (removed_saved or removed_known):
            raise MyWordsError("Word not found.", status_code=404, code="word_not_found")

    def list(self, user: CurrentUser, language_code: str | None = None) -> MyWordsView:
        language = language_code.strip().casefold() if language_code else None
        saved = [SavedWord(**row) for row in self.saved.list_for_user(user.id)]
        known = self.known.list_for_user(user.id)
        ids = list(dict.fromkeys([item.concept_id for item in saved] + [item.concept_id for item in known]))
        concepts = {item.id: item for item in (self.concepts.list_by_ids(ids) if ids else [])
                    if language is None or item.language_code == language}
        return MyWordsView(words=self._views(saved, known, concepts, user,
                                             known_ids={item.concept_id for item in known}))

    def _views(self, saved: list[SavedWord], known: list[KnownWord], concepts: dict, user: CurrentUser, *,
               known_ids: set[UUID]) -> list[MyWordView]:
        saved_by_id = {item.concept_id: item for item in saved}
        known_by_id = {item.concept_id: item for item in known}
        order = list(dict.fromkeys([item.concept_id for item in saved] + [item.concept_id for item in known]))
        ids = [concept_id for concept_id in order if concept_id in concepts]
        mastery = {item.concept_id: item for item in self.mastery.list_for_user_concepts(
            user_id=user.id, concept_ids=ids)} if ids else {}
        due = self.reviews.next_due_by_concept(user_id=user.id, concept_ids=ids) if ids else {}
        views = []
        for concept_id in ids:
            concept = concepts[concept_id]
            entry = saved_by_id.get(concept_id)
            known_entry = known_by_id.get(concept_id)
            gloss = (concept.metadata or {}).get("sense_gloss")
            item = mastery.get(concept_id)
            views.append(MyWordView(
                concept_id=concept_id, language_code=concept.language_code, text=concept.canonical_text,
                kind=concept.type.value if hasattr(concept.type, "value") else str(concept.type),
                gloss=gloss if isinstance(gloss, str) else None,
                list=ConceptList.KNOWN if concept_id in known_ids else ConceptList.SAVED,
                saved=entry is not None, save_source=entry.save_source if entry else None,
                added_at=entry.created_at if entry else (known_entry.created_at if known_entry else None),
                mastery_state=(item.state.value if hasattr(item.state, "value") else str(item.state)) if item else None,
                mastery_overall=item.overall if item else None,
                next_review_at=due.get(concept_id),
            ))
        return views
