"""Stored grammar questions; no word assessment, FSRS, rungs or model calls."""
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.activity.contracts import log_activity
from app.modules.content.contracts import GrammarBank
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.contracts import UserLanguagePreference


class GrammarAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str = Field(min_length=1, max_length=120)
    selected_option_id: str = Field(min_length=1, max_length=20)
    attempt_id: UUID
    bank_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class GrammarReviewError(ValueError):
    def __init__(self, message: str, status_code: int = 422):
        self.status_code = status_code
        super().__init__(message)


class Profiles(Protocol):
    def get_profile_for_user(self, user_id: UUID) -> UserLanguagePreference | None: ...


class Banks(Protocol):
    def for_language(self, language: str, support: str) -> list[GrammarBank]: ...


class Results(Protocol):
    def summary(self, user_id: UUID) -> list[dict]: ...
    def record(self, user_id: UUID, values: dict) -> dict: ...


class GrammarReviewService:
    def __init__(self, *, profiles: Profiles, banks: Banks, results: Results, learning_log=None):
        self.profiles, self.banks, self.results = profiles, banks, results
        self.learning_log = learning_log  # the learning log (activity module); None = not recording

    def _banks(self, user: CurrentUser):
        profile = self.profiles.get_profile_for_user(user.id)
        if profile is None:
            raise GrammarReviewError("language_profile_required", 409)
        support = profile.support_language_code or "vi"
        banks = self.banks.for_language(profile.language_code, support)
        for bank in banks:
            bank.require_approval()
            if bank.language != profile.language_code or bank.support_language != support:
                raise GrammarReviewError("bank_language_mismatch", 503)
        return profile, support, banks

    def catalog(self, user: CurrentUser, *, level=None, topic_key=None, grammar_key=None) -> dict:
        profile, support, banks = self._banks(user)
        view = {"language": profile.language_code, "support_language": support,
                "levels": [bank.level for bank in banks], "bank_hash": None,
                "topics": [], "points": [], "questions": []}
        if not banks:
            return view
        bank = next((bank for bank in banks if level is None or bank.level == level), None)
        if bank is None:
            raise GrammarReviewError("unknown_level")
        if topic_key and topic_key not in {topic.key for topic in bank.topics}:
            raise GrammarReviewError("unknown_topic")
        if grammar_key and grammar_key not in {point.key for point in bank.points}:
            raise GrammarReviewError("unknown_grammar_point")
        totals = {row["grammar_key"]: row for row in self.results.summary(user.id)}
        view["bank_hash"] = bank.content_hash()
        view["topics"] = [topic.model_dump() for topic in bank.topics]
        view["points"] = [{"key": point.key, "title": point.title, "topic_key": point.topic_key,
                           "correct_count": int(totals.get(point.key, {}).get("correct_count", 0)),
                           "incorrect_count": int(totals.get(point.key, {}).get("incorrect_count", 0)),
                           **({"lesson": point.lesson.model_dump(mode="json")} if point.lesson else {})}
                          for point in bank.points]
        if level is not None:
            view["questions"] = [{"id": q.id, "grammar_key": point.key, "prompt": q.prompt,
                                  "options": [option.model_dump() for option in q.options]}
                                 for point in bank.points if (not topic_key or point.topic_key == topic_key)
                                 and (not grammar_key or point.key == grammar_key) for q in point.questions]
        return view

    def answer(self, user: CurrentUser, request: GrammarAnswerRequest) -> dict:
        _, _, banks = self._banks(user)
        bank = next((bank for bank in banks if bank.content_hash() == request.bank_hash), None)
        if bank is None:
            raise GrammarReviewError("bank_changed_or_unavailable", 409)
        for point in bank.points:
            for q in point.questions:
                if q.id != request.question_id:
                    continue
                if request.selected_option_id not in {option.id for option in q.options}:
                    raise GrammarReviewError("unknown_option")
                correct = q.correct_option_id == request.selected_option_id
                stored = self.results.record(user.id, {
                    "attempt_id": str(request.attempt_id), "bank_hash": request.bank_hash,
                    "question_id": q.id, "grammar_key": point.key, "language_code": bank.language,
                    "bank_version": bank.version, "selected_option_id": request.selected_option_id,
                    "is_correct": correct})
                if stored.get("conflict"):
                    raise GrammarReviewError("attempt_conflict", 409)
                log_activity(self.learning_log, user_id=user.id, language_code=bank.language,
                             client_event_id=f"grammar_exercise:{request.attempt_id}", kind="grammar_exercise",
                             outcome="correct" if correct else "incorrect", item_type="grammar_point",
                             item_id=point.key, detail={"question_id": q.id, "level": bank.level})
                return {"attempt_id": str(request.attempt_id), "question_id": q.id,
                        "is_correct": correct, "correct_option_id": q.correct_option_id, "explanation": q.explanation}
        raise GrammarReviewError("unknown_question")
