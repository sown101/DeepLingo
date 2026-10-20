"""A provider built on its first call, so a request that never calls a model needs no AI configuration."""
from __future__ import annotations

from typing import Callable

from app.platform.llm.port import LLMProvider, LLMProviderError, LLMProviderFailureCategory, TStructuredResponse


class LazyLLMProvider:
    """Defers `factory()` to the first `generate_structured` call.

    A construction failure surfaces there as an LLMProviderError, which every consumer already
    treats as a provider failure and fails closed on. Before the first call the names are the
    unresolved placeholders below; consumers read them only around a call (logging, provenance).
    """

    def __init__(self, factory: Callable[[], LLMProvider], *, provider_name: str = "unresolved"):
        self._factory = factory
        self._provider: LLMProvider | None = None
        self._provider_name = provider_name

    @property
    def provider_name(self) -> str:
        return self._provider.provider_name if self._provider is not None else self._provider_name

    @property
    def model_name(self) -> str:
        return self._provider.model_name if self._provider is not None else "unresolved"

    def generate_structured(
        self,
        prompt: str,
        response_model: type[TStructuredResponse],
        *,
        system_prompt: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2000,
    ) -> TStructuredResponse:
        return self._resolve().generate_structured(
            prompt, response_model, system_prompt=system_prompt, temperature=temperature, max_tokens=max_tokens,
        )

    def _resolve(self) -> LLMProvider:
        if self._provider is None:
            try:
                self._provider = self._factory()
            except LLMProviderError:
                raise
            except Exception as exc:  # a misconfigured client is a configuration failure, never a learner result
                raise LLMProviderError(
                    "AI provider could not be built", category=LLMProviderFailureCategory.CONFIGURATION,
                ) from exc
        return self._provider

