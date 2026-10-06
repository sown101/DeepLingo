from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LearnerInitializationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language_codes: list[str] = Field(default_factory=list)
    create_profile: bool = True

    @field_validator("language_codes")
    @classmethod
    def normalize_language_codes(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for code in value:
            text = (code or "").strip().casefold()
            if not text:
                raise ValueError("language_codes cannot contain empty values")
            if text not in seen:
                normalized.append(text)
                seen.add(text)
        return normalized


class LanguagePreferenceUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_level: str | None = None
    learning_goal: str | None = None
    is_primary: bool = False
    preferences: dict[str, Any] = Field(default_factory=dict)


class LearnerLanguageProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learning_language: str
    support_language: str

    @field_validator("learning_language", "support_language")
    @classmethod
    def normalize_language_code(cls, value: str) -> str:
        normalized = (value or "").strip().casefold()
        if not normalized:
            raise ValueError("language code cannot be empty")
        return normalized
