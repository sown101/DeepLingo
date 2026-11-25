"""Language names shared by the speaking and agent prompts."""
from __future__ import annotations

_LANGUAGE_NAMES = {
    "en": "English", "vi": "Vietnamese", "ja": "Japanese", "zh": "Chinese", "ko": "Korean",
    "fr": "French", "de": "German", "es": "Spanish", "it": "Italian", "pt": "Portuguese",
    "th": "Thai", "ar": "Arabic", "hi": "Hindi", "ru": "Russian",
}


def language_name(language_code: str) -> str:
    primary = (language_code or "").split("-")[0].casefold()
    return _LANGUAGE_NAMES.get(primary, language_code)
