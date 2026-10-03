from __future__ import annotations

import json
import logging
from enum import Enum
from typing import Protocol, TypeVar

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.domain.models.extraction import LLMCandidateResponse

TStructuredResponse = TypeVar("TStructuredResponse", bound=BaseModel)
logger = logging.getLogger(__name__)


class LLMProviderFailureCategory(str, Enum):
    CONFIGURATION = "provider_configuration"
    TRANSPORT = "transport_failure"
    EMPTY_RESPONSE = "provider_empty_response"
    REFUSAL = "provider_refusal"
    SCHEMA_VIOLATION = "provider_schema_violation"
    INCOMPATIBLE_RESPONSE = "provider_incompatible_response"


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
        response_model: type[TStructuredResponse] = LLMCandidateResponse,
        *,
        system_prompt: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2000,
    ) -> TStructuredResponse:
        ...


class OpenAICompatibleLLMProvider:
    provider_name = "openai_compatible"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model_name: str | None = None,
        timeout_seconds: float | None = None,
    ):
        if settings.AI_PROVIDER_MODE != "openai_compatible":
            raise LLMProviderError(
                "Configured AI provider mode is incompatible",
                category=LLMProviderFailureCategory.INCOMPATIBLE_RESPONSE,
            )
        if settings.AI_STRUCTURED_OUTPUT_MODE != "json_schema":
            raise LLMProviderError(
                "Configured structured-output mode is incompatible",
                category=LLMProviderFailureCategory.INCOMPATIBLE_RESPONSE,
            )
        resolved_api_key = api_key or settings.ai_runtime_api_key
        resolved_base_url = base_url or settings.AI_BASE_URL
        resolved_model = model_name or settings.AI_EXTRACTION_MODEL or settings.AI_MODEL_NAME
        resolved_timeout = timeout_seconds or settings.AI_PROVIDER_TIMEOUT_SECONDS
        if not resolved_api_key or not resolved_base_url or not resolved_model or resolved_timeout <= 0:
            raise LLMProviderError(
                "AI provider configuration is incomplete",
                category=LLMProviderFailureCategory.CONFIGURATION,
            )
        self.model_name = resolved_model
        self._require_supported_parameters = settings.AI_PROVIDER == "openrouter"
        self.client = OpenAI(
            api_key=resolved_api_key,
            base_url=resolved_base_url,
            timeout=resolved_timeout,
            max_retries=0,
        )

    def generate_structured(
        self,
        prompt: str,
        response_model: type[TStructuredResponse] = LLMCandidateResponse,
        *,
        system_prompt: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2000,
    ) -> TStructuredResponse:
        try:
            request_options = (
                {"extra_body": {"provider": {"require_parameters": True}}}
                if self._require_supported_parameters else {}
            )
            response = self.client.beta.chat.completions.parse(
                model=self.model_name,
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                        or "You extract source-grounded language-learning candidates and return JSON only.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_model,
                **request_options,
            )
            if not response.choices:
                raise LLMProviderError(
                    "Provider returned no structured choices",
                    category=LLMProviderFailureCategory.EMPTY_RESPONSE,
                )
            message = response.choices[0].message
            refusal = getattr(message, "refusal", None)
            if refusal:
                raise LLMProviderError(
                    "Provider refused structured generation",
                    category=LLMProviderFailureCategory.REFUSAL,
                )
            parsed = getattr(message, "parsed", None)
            if parsed is None:
                raise LLMProviderError(
                    "Provider returned no parsed structured result",
                    category=LLMProviderFailureCategory.EMPTY_RESPONSE,
                )
            if isinstance(parsed, response_model):
                return parsed
            return response_model.model_validate(parsed)
        except (ValidationError, json.JSONDecodeError) as exc:
            error = LLMProviderError(
                "Provider result violated the canonical schema",
                category=LLMProviderFailureCategory.SCHEMA_VIOLATION,
            )
            _log_provider_failure(error, provider=self, response_model=response_model)
            raise error from exc
        except APIStatusError as exc:
            category = (
                LLMProviderFailureCategory.CONFIGURATION if exc.status_code in {401, 403}
                else LLMProviderFailureCategory.INCOMPATIBLE_RESPONSE
                if exc.status_code in {400, 422}
                else LLMProviderFailureCategory.TRANSPORT
            )
            error = LLMProviderError("Structured generation provider failed", category=category, http_status=exc.status_code)
            _log_provider_failure(
                error, provider=self, response_model=response_model,
                http_status=exc.status_code,
            )
            raise error from exc
        except (APITimeoutError, APIConnectionError) as exc:
            error = LLMProviderError(
                "Structured generation provider failed",
                category=LLMProviderFailureCategory.TRANSPORT,
            )
            _log_provider_failure(error, provider=self, response_model=response_model)
            raise error from exc
        except Exception as exc:
            if isinstance(exc, LLMProviderError):
                _log_provider_failure(exc, provider=self, response_model=response_model)
                raise
            error = LLMProviderError(
                "Structured generation provider failed",
                category=LLMProviderFailureCategory.TRANSPORT,
            )
            _log_provider_failure(error, provider=self, response_model=response_model)
            raise error from exc


def _log_provider_failure(
    error: LLMProviderError, *, provider, response_model: type[BaseModel],
    http_status: int | None = None,
) -> None:
    logger.warning(
        "structured_provider_failure category=%s provider=%s model=%s response_model=%s http_status=%s",
        error.category.value,
        provider.provider_name,
        provider.model_name,
        response_model.__name__,
        http_status,
    )
