"""Vendor-neutral structured-LLM port shared by consuming modules."""
from __future__ import annotations

from enum import Enum
from typing import Protocol, TypeVar

from pydantic import BaseModel

TStructuredResponse = TypeVar("TStructuredResponse", bound=BaseModel)


class LLMProviderFailureCategory(str, Enum):
    CONFIGURATION = "provider_configuration"
    TRANSPORT = "transport_failure"
    EMPTY_RESPONSE = "provider_empty_response"
    REFUSAL = "provider_refusal"
    SCHEMA_VIOLATION = "provider_schema_violation"
    INCOMPATIBLE_RESPONSE = "provider_incompatible_response"
    # M2.3c: the request was refused before it was sent, by the cost budget. Not a provider fault, not learner evidence.
    BUDGET_EXHAUSTED = "provider_budget_exhausted"
    BUDGET_UNAVAILABLE = "provider_budget_unavailable"


class LLMProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        category: LLMProviderFailureCategory = LLMProviderFailureCategory.TRANSPORT,
        http_status: int | None = None,
    ):
        super().__init__(message)
        self.category = category
        self.http_status = http_status


class LLMProvider(Protocol):
    provider_name: str
    model_name: str

    def generate_structured(
        self,
        prompt: str,
        response_model: type[TStructuredResponse],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2000,
    ) -> TStructuredResponse:
        ...
