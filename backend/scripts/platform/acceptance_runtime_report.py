"""Effective runtime of each AI and speech client, read from the app's own settings with the same fallback chains the
wiring uses. Prints names, sources, hosts and paths only; never a key or a full URL with credentials.

An empty override is not "not chosen": a client whose override is empty takes the fallback named in `source`.
"""
from __future__ import annotations

import json
from urllib.parse import urlparse


def _endpoint(url: str) -> dict[str, str]:
    parsed = urlparse(url)
    return {"scheme": parsed.scheme, "host": parsed.hostname or "", "path": parsed.path or "/"}


def resolve(settings) -> list[dict]:
    """One row per client. `source` names the setting whose value took effect."""
    provider = settings.AI_PROVIDER
    api_key_present = bool(settings.ai_runtime_api_key)
    text_endpoint = _endpoint(settings.ai_runtime_base_url)

    def llm(client: str, override: str, override_name: str, fallback_name: str, fallback: str) -> dict:
        model, source = (override, override_name) if override else (fallback, fallback_name)
        return {"client": client, "provider": provider, "model": model, "source": source,
                "endpoint": text_endpoint, "key_present": api_key_present}

    coach_model = settings.COMPANION_MODEL or settings.SPEAKING_COACH_MODEL
    coach_source = "COMPANION_MODEL" if settings.COMPANION_MODEL else "SPEAKING_COACH_MODEL"
    rows = [
        llm("region preparation questions and enrichment", settings.AI_EXTRACTION_MODEL, "AI_EXTRACTION_MODEL",
            "AI_MODEL_NAME", settings.AI_MODEL_NAME),
        llm("companion turn and opening", coach_model, coach_source, "AI_MODEL_NAME", settings.AI_MODEL_NAME),
        llm("companion and jam speech-to-text", settings.SPEAKING_TRANSCRIPTION_MODEL, "SPEAKING_TRANSCRIPTION_MODEL",
            "AI_MODEL_NAME", settings.AI_MODEL_NAME),
    ]
    azure_ready = bool(settings.AZURE_SPEECH_KEY and settings.AZURE_SPEECH_REGION)
    rows.append({"client": "shadowing pronunciation assessment", "provider": "azure" if azure_ready else "none",
                 "model": "pronunciation assessment (conversation endpoint)",
                 "source": "AZURE_SPEECH_KEY and AZURE_SPEECH_REGION", "enabled": azure_ready,
                 "endpoint": {"scheme": "https", "host": f"{settings.AZURE_SPEECH_REGION}.stt.speech.microsoft.com",
                              "path": "/speech/recognition/conversation/cognitiveservices/v1"} if azure_ready else None,
                 "key_present": bool(settings.AZURE_SPEECH_KEY)})
    tts_on = settings.COMPANION_TTS_PROVIDER == "azure" and azure_ready
    rows.append({"client": "companion text to speech", "provider": "azure" if tts_on else "none",
                 "model": "neural voice", "source": "COMPANION_TTS_PROVIDER",
                 "enabled": tts_on,
                 "endpoint": {"scheme": "https", "host": f"{settings.AZURE_SPEECH_REGION}.tts.speech.microsoft.com",
                              "path": "/cognitiveservices/v1"} if tts_on else None,
                 "key_present": bool(settings.AZURE_SPEECH_KEY)})
    transcript_native = settings.CONTENT_TRANSCRIPT_SOURCE == "gemini_youtube"
    rows.append({"client": "video transcript (native Gemini)", "provider": "gemini" if transcript_native else "caption_track",
                 "model": settings.AI_TRANSCRIPTION_MODEL if transcript_native else "",
                 "source": "CONTENT_TRANSCRIPT_SOURCE", "enabled": transcript_native,
                 "endpoint": None, "key_present": bool(settings.GEMINI_API_KEY)})
    rows.append({"client": "realtime companion (Gemini Live)", "provider": "gemini_live" if settings.COMPANION_REALTIME_ENABLED else "none",
                 "model": settings.COMPANION_REALTIME_MODEL, "source": "COMPANION_REALTIME_ENABLED",
                 "enabled": settings.COMPANION_REALTIME_ENABLED, "endpoint": None, "key_present": None})
    rows.append({"client": "cost ledger", "provider": "postgres", "model": "", "source": "AI_COST_LEDGER_MODE",
                 "mode": settings.AI_COST_LEDGER_MODE, "endpoint": None, "key_present": None})
    return rows


def main() -> None:
    from app.platform.config import settings

    print(json.dumps(resolve(settings), indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
