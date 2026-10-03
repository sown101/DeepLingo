"""Learner-safe Concept-in-one-occurrence projection."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ConceptInteractionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    library_item_id: UUID
    learning_object_id: UUID
    expression: str = Field(min_length=1, max_length=500)
    occurrence_text: str = Field(min_length=1)
    source_segment_text: str = Field(min_length=1)
    start_codepoint: int = Field(ge=0)
    end_codepoint: int = Field(gt=0)
    learning_language_code: str = Field(min_length=1)
    support_language_code: str = Field(min_length=1)
    contextual_meaning: str = Field(min_length=1, max_length=600)
    explanation: str | None = Field(default=None, max_length=600)

    @model_validator(mode="after")
    def exact_occurrence(self):
        if not 0 <= self.start_codepoint < self.end_codepoint <= len(self.source_segment_text):
            raise ValueError("Occurrence span is outside its source segment")
        if self.source_segment_text[self.start_codepoint:self.end_codepoint] != self.occurrence_text:
            raise ValueError("Occurrence text differs from its source segment")
        if not self.contextual_meaning.strip() or (self.explanation is not None and not self.explanation.strip()):
            raise ValueError("Concept context must be meaningful")
        return self
