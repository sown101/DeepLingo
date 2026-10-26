from __future__ import annotations

import base64
import json
import logging
import threading
from datetime import UTC, datetime
from typing import Callable

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI
from pydantic import BaseModel, ValidationError

from app.platform.config import settings
from app.platform.llm.cost_ledger import (
    AIBudgetError,
    AIBudgetExhausted,
    AIBudgetIdConflict,
    AIBudgetMisconfigured,
    AIBudgetScopeLocked,
    AIBudgetUnavailable,
    SupabaseAICostLedger,
)
from app.platform.llm.cost_recording import build_recording_client
from app.platform.llm.usage import current_usage_scope
from app.platform.llm.port import (
    LLMProvider,
    LLMProviderError,
    LLMProviderFailureCategory,
    TStructuredResponse,
)

logger = logging.getLogger(__name__)


_CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
# The OpenAI SDK requires a key; GoogleADCAuth replaces the header on every request.
_ADC_PLACEHOLDER_API_KEY = "application-default-credentials"


class ProviderCredentialsError(Exception):
    """Application Default Credentials are missing or could not be refreshed."""


def _load_google_default_credentials():
    import google.auth

    credentials, _ = google.auth.default(scopes=[_CLOUD_PLATFORM_SCOPE])
    return credentials


def _google_transport_request():
    from google.auth.transport.requests import Request

    return Request()


class GoogleADCAuth(httpx.Auth):
    """Attach a fresh Google OAuth access token from Application Default Credentials."""

    def __init__(
        self,
        load_credentials: Callable[[], object] = _load_google_default_credentials,
        transport_request: Callable[[], object] = _google_transport_request,
    ):
        self._load_credentials = load_credentials
        self._transport_request = transport_request
        self._credentials = None
        self._lock = threading.Lock()

    def auth_flow(self, request: httpx.Request):
        request.headers.update(self._authorization_headers(request))
        yield request

    def _authorization_headers(self, request: httpx.Request) -> dict[str, str]:
        import google.auth.exceptions

        headers: dict[str, str] = {}
        try:
            with self._lock:
                if self._credentials is None:
                    self._credentials = self._load_credentials()
                # Refreshes the token when it is missing or near expiry, and adds
                # the quota-project header for user credentials.
                self._credentials.before_request(
                    self._transport_request(), request.method, str(request.url), headers,
                )
        except google.auth.exceptions.GoogleAuthError as exc:
            raise ProviderCredentialsError("Application Default Credentials are unavailable") from exc
        return headers


_shared_adc_auth: GoogleADCAuth | None = None
_shared_adc_auth_lock = threading.Lock()


def _application_default_auth() -> GoogleADCAuth:
    global _shared_adc_auth
    with _shared_adc_auth_lock:
        if _shared_adc_auth is None:
            _shared_adc_auth = GoogleADCAuth()
        return _shared_adc_auth


def create_openai_compatible_client(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout_seconds: float | None = None,
) -> OpenAI:
    """Build the configured OpenAI-compatible client; Vertex authenticates via ADC."""
    resolved_base_url = base_url or settings.ai_runtime_base_url
    resolved_timeout = timeout_seconds or settings.AI_PROVIDER_TIMEOUT_SECONDS
    # M2.3b: with AI_COST_LEDGER_MODE=record the AI host's transport is wrapped, proxies included (cost_recording.py).
    recording = {
        "base_url": resolved_base_url, "timeout_seconds": resolved_timeout, "mode": settings.AI_COST_LEDGER_MODE,
        "prices_raw": settings.AI_COST_PRICES, "provider": settings.AI_PROVIDER, "ledger": _cost_ledger,
        "caps": {"region_preparation": settings.AI_BUDGET_REGION_CAP_USD,
                 "video_preparation": settings.AI_BUDGET_VIDEO_CAP_USD},
    }
    if settings.ai_uses_application_default_credentials and api_key is None:
        adc_options = {"auth": _application_default_auth(), "timeout": resolved_timeout}
        http_client = build_recording_client(**recording, **adc_options) or httpx.Client(**adc_options)
        return OpenAI(
            api_key=_ADC_PLACEHOLDER_API_KEY,
            base_url=resolved_base_url,
            timeout=resolved_timeout,
            max_retries=0,
            http_client=http_client,
        )
    http_client = build_recording_client(**recording, timeout=resolved_timeout)
    return OpenAI(
        api_key=api_key or settings.ai_runtime_api_key,
        base_url=resolved_base_url,
        timeout=resolved_timeout,
        max_retries=0,
        **({"http_client": http_client} if http_client is not None else {}),
    )


def _budget_category(error: BaseException) -> LLMProviderFailureCategory | None:
    """The budget category of a refusal found on the cause chain, or None when the failure is not a budget refusal."""
    current: BaseException | None = error
    while current is not None:
        if isinstance(current, (AIBudgetExhausted, AIBudgetScopeLocked)):
            return LLMProviderFailureCategory.BUDGET_EXHAUSTED
        if isinstance(current, (AIBudgetMisconfigured, AIBudgetIdConflict)):
            return LLMProviderFailureCategory.CONFIGURATION
        if isinstance(current, (AIBudgetUnavailable, AIBudgetError)):
            return LLMProviderFailureCategory.BUDGET_UNAVAILABLE
        current = current.__cause__
    return None


def _cost_ledger() -> SupabaseAICostLedger:
    from app.platform.supabase import supabase_service

    if supabase_service is None:
        raise RuntimeError("Supabase service client is not configured")
    return SupabaseAICostLedger(supabase_service)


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
        uses_adc = settings.ai_uses_application_default_credentials and api_key is None
        resolved_api_key = api_key or settings.ai_runtime_api_key
        resolved_base_url = base_url or settings.ai_runtime_base_url
        resolved_model = model_name or settings.AI_EXTRACTION_MODEL or settings.AI_MODEL_NAME
        resolved_timeout = timeout_seconds or settings.AI_PROVIDER_TIMEOUT_SECONDS
        if (
            not (uses_adc or resolved_api_key) or not resolved_base_url
            or not resolved_model or resolved_timeout <= 0
        ):
            raise LLMProviderError(
                "AI provider configuration is incomplete",
                category=LLMProviderFailureCategory.CONFIGURATION,
            )
        self.model_name = resolved_model
        self._require_supported_parameters = settings.AI_PROVIDER == "openrouter"
        self.client = create_openai_compatible_client(
            api_key=api_key,
            base_url=resolved_base_url,
            timeout_seconds=resolved_timeout,
        )

    def generate_structured(
        self,
        prompt: str,
        response_model: type[TStructuredResponse],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2000,
    ) -> TStructuredResponse:
        return self._parse_structured(
            [
                {
                    "role": "system",
                    "content": system_prompt
                    or "You extract source-grounded language-learning candidates and return JSON only.",
                },
                {"role": "user", "content": prompt},
            ],
            response_model,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def generate_structured_with_audio(
        self,
        prompt: str,
        wav_audio: bytes,
        response_model: type[TStructuredResponse],
        *,
        system_prompt: str,
        temperature: float = 0.0,
        max_tokens: int = 1000,
    ) -> TStructuredResponse:
        """Structured generation over one WAV clip, with the same failure taxonomy."""
        if not wav_audio:
            raise LLMProviderError(
                "Audio input is empty",
                category=LLMProviderFailureCategory.INCOMPATIBLE_RESPONSE,
            )
        return self._parse_structured(
            [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "input_audio",
                            "input_audio": {"data": base64.b64encode(wav_audio).decode("ascii"), "format": "wav"},
                        },
                    ],
                },
            ],
            response_model,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def _parse_structured(
        self,
        messages: list[dict],
        response_model: type[TStructuredResponse],
        *,
        temperature: float,
        max_tokens: int,
    ) -> TStructuredResponse:
        try:
            request_options = (
                {"extra_body": {"provider": {"require_parameters": True}}}
                if self._require_supported_parameters else {}
            )
            response = self.client.beta.chat.completions.parse(
                model=self.model_name,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_model,
                **request_options,
            )
            # Billed even when the result is later rejected, so record before validation.
            _log_usage(response, provider=self, response_model=response_model)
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
            # Missing or unrefreshable credentials are a deployment fault, not a learner signal. A budget refusal
            # happened before the request was sent (M2.3c): it is typed, not a transport failure.
            error = LLMProviderError(
                "Structured generation provider failed",
                category=(
                    _budget_category(exc)
                    or (
                        LLMProviderFailureCategory.CONFIGURATION
                        if isinstance(exc.__cause__, ProviderCredentialsError)
                        else LLMProviderFailureCategory.TRANSPORT
                    )
                ),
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


def _log_usage(response, *, provider, response_model: type[BaseModel]) -> None:
    """Token counts only: no prompt, output, learner or key material is logged. `scope` (M1 S7) names
    the region or Library item the call is spent on; `at` is UTC so it can be matched to sessions."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return
    details = getattr(usage, "completion_tokens_details", None)
    logger.info(
        "llm_usage provider=%s model=%s response_model=%s prompt_tokens=%s completion_tokens=%s reasoning_tokens=%s"
        " scope=%s at=%s",
        provider.provider_name,
        provider.model_name,
        response_model.__name__,
        getattr(usage, "prompt_tokens", None),
        getattr(usage, "completion_tokens", None),
        getattr(details, "reasoning_tokens", None) if details is not None else None,
        current_usage_scope(),
        datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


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
