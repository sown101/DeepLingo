# app/features/shadowing/service.py
import os, json, asyncio, subprocess, tempfile
import azure.cognitiveservices.speech as speechsdk
from app.features.shadowing.schemas import (
    ShadowingScoreResponse, WordResult, PhonemeResult
)
from app.features.shadowing.exceptions import (
    ShadowingServiceError, NoSpeechDetectedError
)
import logging

logger = logging.getLogger(__name__)

_LOCALE = {
    "zh": "zh-CN", "zh-TW": "zh-TW",
    "ja": "ja-JP", "ko": "ko-KR",
    "en": "en-US", "vi": "vi-VN",
}

class ShadowingService:
    def __init__(self):
        self.speech_key = os.getenv("AZURE_SPEECH_KEY", "")
        self.speech_region = os.getenv("AZURE_SPEECH_REGION", "eastasia")

    def _normalize_to_wav_16k_mono(self, src_path: str) -> str:
        fd, dst_path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)

        try:
            result = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i", src_path,
                    "-ar", "16000",
                    "-ac", "1",
                    "-sample_fmt", "s16",
                    "-f", "wav",
                    dst_path,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            logger.info("ffmpeg convert ok: %s -> %s", src_path, dst_path)
            if result.stderr:
                logger.debug("ffmpeg stderr: %s", result.stderr)
            return dst_path
        except FileNotFoundError:
            raise ShadowingServiceError("Không tìm thấy ffmpeg trên hệ thống")
        except subprocess.CalledProcessError as e:
            logger.error("ffmpeg convert failed: %s", e.stderr)
            try:
                os.unlink(dst_path)
            except OSError:
                pass
            raise ShadowingServiceError(
                f"Không thể chuyển audio sang WAV chuẩn. {e.stderr}"
            )

    async def assess(
        self,
        audio_path: str,
        reference_text: str,
        language: str = "zh",
    ) -> ShadowingScoreResponse:
        locale = _LOCALE.get(language, "zh-CN")

        wav_path = None
        try:
            wav_path = await asyncio.to_thread(
                self._normalize_to_wav_16k_mono,
                audio_path,
            )

            cfg = speechsdk.SpeechConfig(
                subscription=self.speech_key,
                region=self.speech_region,
            )
            cfg.speech_recognition_language = locale

            pa_cfg = speechsdk.PronunciationAssessmentConfig(
                reference_text=reference_text,
                grading_system=speechsdk.PronunciationAssessmentGradingSystem.HundredMark,
                granularity=speechsdk.PronunciationAssessmentGranularity.Phoneme,
                enable_miscue=True,
            )

            if locale == "en-US":
                pa_cfg.phoneme_alphabet = "IPA"

            recognizer = speechsdk.SpeechRecognizer(
                speech_config=cfg,
                audio_config=speechsdk.audio.AudioConfig(filename=wav_path),
            )
            pa_cfg.apply_to(recognizer)

            res = await asyncio.get_event_loop().run_in_executor(
                None, recognizer.recognize_once
            )
        finally:
            if wav_path:
                try:
                    os.unlink(wav_path)
                except OSError:
                    pass

        if res.reason == speechsdk.ResultReason.NoMatch:
            raise NoSpeechDetectedError("Không nhận được giọng nói")
        if res.reason == speechsdk.ResultReason.Canceled:
            detail = speechsdk.CancellationDetails.from_result(res)
            raise ShadowingServiceError(f"Azure error: {detail.error_details}")

        try:
            pa = speechsdk.PronunciationAssessmentResult.from_result(res)
        except AttributeError:
            pa = speechsdk.PronunciationAssessmentResult(res)
        raw = json.loads(
            res.properties.get(
                speechsdk.PropertyId.SpeechServiceResponse_JsonResult,
                "{}"
            )
        )

        words = self._parse_words(raw)
        return ShadowingScoreResponse(
            accuracy_score=pa.accuracy_score,
            fluency_score=pa.fluency_score,
            completeness_score=pa.completeness_score,
            pronunciation_score=pa.pronunciation_score,
            words=words,
            recognized_text=res.text,
            feedback=self._feedback(pa, words),
        )

    def _parse_words(self, raw: dict) -> list[WordResult]:
        out = []
        for w in (raw.get("NBest") or [{}])[0].get("Words", []):
            pa = w.get("PronunciationAssessment", {})
            out.append(WordResult(
                word=w.get("Word", ""),
                accuracy_score=pa.get("AccuracyScore", 0),
                error_type=pa.get("ErrorType", "None"),
                phonemes=[
                    PhonemeResult(
                        phoneme=p.get("Phoneme", ""),
                        accuracy_score=p.get("PronunciationAssessment", {}).get("AccuracyScore", 0),
                    )
                    for p in w.get("Phonemes", [])
                ],
            ))
        return out

    def _feedback(self, pa, words: list[WordResult]) -> str:
        s = pa.pronunciation_score
        bad = [w.word for w in words if w.accuracy_score < 60 and w.error_type not in ("None", "Omission")]
        missed = [w.word for w in words if w.error_type == "Omission"]

        msg = ("Phát âm rất tốt! 🎉" if s >= 90 else
               "Phát âm khá tốt." if s >= 75 else
               "Cần luyện thêm." if s >= 55 else
               "Hãy nghe lại và thử lại nhé.")
        if bad:
            msg += f" Chú ý: {', '.join(bad[:3])}."
        if missed:
            msg += f" Bị bỏ sót: {', '.join(missed[:3])}."
        if pa.fluency_score < 70:
            msg += " Cần nói trôi chảy hơn."
        return msg