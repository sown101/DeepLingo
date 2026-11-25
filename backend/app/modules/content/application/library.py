import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.library import (
    ContentProcessingFailureCode,
    LearnerVideoImportResponse,
    LibraryVideoDetail,
    LibraryVideoFailure,
    LibraryVideoSummary,
    LearningPreparationStatus,
    ProductVideoProcessingStatus,
    WholeVideoPreparationView,
)
from app.modules.content.domain.catalog import Video
from app.modules.content.application.ingestion import FAILURE_MESSAGES, ContentIngestionService
from app.modules.content.application.store_ports import (
    ContentWorkAdmissionConflict,
    ContentWorkBackpressure,
    LearnerVideoStore,
    VideoStore,
    VideoTranscriptStore,
    VideoWorkIntentStore,
)


logger = logging.getLogger(__name__)


class LearnerLibraryError(ValueError):
    def __init__(self, message: str, *, status_code: int, code: str, retry_after_seconds: int | None = None):
        self.status_code = status_code
        self.code = code
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)


@dataclass(frozen=True)
class ImportBudgetDecision:
    allowed: bool
    charged: bool
    used: int
    limit: int
    reset_at: datetime | None


class NewVideoImportBudget(Protocol):
    """O12: charges a learner one slot for a video that still needs AI work (idempotent per video)."""

    def charge(self, *, user_id: UUID, video_id: UUID) -> ImportBudgetDecision: ...


class LearnerLibraryService:
    def __init__(
        self,
        *,
        library: LearnerVideoStore,
        videos: VideoStore,
        transcripts: VideoTranscriptStore,
        ingestion: ContentIngestionService,
        work_intents: VideoWorkIntentStore,
        dispatcher,
        import_budget: NewVideoImportBudget | None = None,
        all_items=None,
        preferences=None,
        language_preparations=None,
    ):
        self.import_budget = import_budget
        self.library = library
        self.all_items = all_items
        self.videos = videos
        self.transcripts = transcripts
        self.ingestion = ingestion
        self.work_intents = work_intents
        self.dispatcher = dispatcher
        self.preferences = preferences
        self.language_preparations = language_preparations

    def import_video(self, current_user: CurrentUser, url: str) -> LearnerVideoImportResponse:
        video, _ = self.ingestion.prepare_video(url)
        if video.id is None:
            raise LearnerLibraryError(
                "Video preparation did not return persistent identity.",
                status_code=503,
                code="video_identity_unavailable",
            )
        if self.import_budget is not None:
            self._charge_import(current_user, video)
        admitted = self._admit(
            user_id=current_user.id, video_id=video.id, action="import",
        )
        if admitted.dispatch_now:
            self._dispatch_best_effort(admitted.intent_id)
        return LearnerVideoImportResponse(
            command_status=admitted.command_status,
            item=self._detail(current_user.id, admitted.association, admitted.video),
        )

    def retry_video(
        self,
        current_user: CurrentUser,
        library_item_id: UUID,
    ) -> LearnerVideoImportResponse:
        association = self._association_for_user(current_user, library_item_id)
        video = self._video(association.video_id)
        if video.processing_status != "failed" or not video.processing_retryable:
            raise LearnerLibraryError(
                "This Library item cannot be retried.",
                status_code=409,
                code="video_not_retryable",
            )
        try:
            admitted = self._admit(
                user_id=current_user.id, video_id=video.id,
                action="retry_transcript", library_item_id=association.id,
            )
        except ContentWorkAdmissionConflict as exc:
            raise LearnerLibraryError(
                "This Library item cannot be retried.", status_code=409, code="video_not_retryable",
            ) from exc
        if admitted.dispatch_now:
            self._dispatch_best_effort(admitted.intent_id)
        return LearnerVideoImportResponse(
            command_status=admitted.command_status,
            item=self._detail(current_user.id, admitted.association, admitted.video),
        )

    def list_videos(self, current_user: CurrentUser) -> list[LibraryVideoSummary]:
        summaries: list[LibraryVideoSummary] = []
        associations = (self.all_items(current_user.id) if self.all_items is not None
                        else self.library.list_for_user(current_user.id))
        videos = self.videos.get_many_by_ids([association.video_id for association in associations])
        languages = {}
        if self.preferences is not None and any(video.learning_status == "ready" for video in videos.values()):
            try:
                languages = {row.language_code: row.support_language_code
                             for row in self.preferences.list_for_user(current_user.id)}
            except Exception as exc:
                logger.warning("Library support language unavailable error=%s", type(exc).__name__)
        localized = self._local_preparations(current_user.id, list(videos))
        for association in associations:
            video = videos.get(association.video_id)
            if video is not None:
                summaries.append(self._summary(association, video, languages.get(video.original_language_code),
                                               preparation=localized.get(video.id)))
        return summaries

    def prepare_for_support_language(self, current_user: CurrentUser, library_item_id: UUID) -> WholeVideoPreparationView:
        if self.language_preparations is None:
            return WholeVideoPreparationView(status="not_started")
        result = self.language_preparations.admit(current_user.id, library_item_id)
        if result["status"] == "not_found":
            raise LearnerLibraryError("Library item not found.", status_code=404, code="library_item_not_found")
        if intent := result.get("intent_id"):
            self._dispatch_best_effort(UUID(intent))
        return WholeVideoPreparationView(status=result["status"])

    def _local_preparations(self, user_id: UUID, video_ids: list[UUID]) -> dict:
        if self.language_preparations is None:
            return {}
        try:
            return self.language_preparations.for_videos(user_id, video_ids)
        except Exception as exc:
            logger.warning("Video language readiness unavailable error=%s", type(exc).__name__)
            return {}

    def get_video(self, current_user: CurrentUser, library_item_id: UUID) -> LibraryVideoDetail:
        association = self._association_for_user(current_user, library_item_id)
        return self._detail(current_user.id, association, self._video(association.video_id))

    def retry_learning(self, current_user: CurrentUser, library_item_id: UUID) -> LearnerVideoImportResponse:
        association = self._association_for_user(current_user, library_item_id)
        video = self._video(association.video_id)
        if video.processing_status not in {"transcript_ready", "learning_objects_ready"}:
            raise LearnerLibraryError(
                "Video transcript is not ready.", status_code=409, code="content_not_ready",
            )
        local = self._local_preparations(current_user.id, [video.id]).get(video.id)
        if local and local["status"] == "failed":
            admitted = self.language_preparations.admit(current_user.id, library_item_id, retry=True)
            if admitted["status"] == "busy":
                raise LearnerLibraryError("Video preparation is busy.", status_code=503, code="preparation_busy")
            if admitted["status"] != "processing":
                raise LearnerLibraryError("Learning preparation cannot be retried.", status_code=409,
                                          code="learning_not_retryable")
            if intent := admitted.get("intent_id"):
                self._dispatch_best_effort(UUID(intent))
            return LearnerVideoImportResponse(command_status="retry_queued", item=self._detail(current_user.id, association, video))
        if video.learning_status != "failed" or not video.learning_retryable:
            raise LearnerLibraryError(
                "Learning preparation cannot be retried.", status_code=409, code="learning_not_retryable",
            )
        try:
            admitted = self._admit(
                user_id=current_user.id, video_id=video.id,
                action="retry_preparation", library_item_id=association.id,
            )
        except ContentWorkAdmissionConflict as exc:
            raise LearnerLibraryError(
                "Learning preparation cannot be retried.", status_code=409, code="learning_not_retryable",
            ) from exc
        if admitted.dispatch_now:
            self._dispatch_best_effort(admitted.intent_id)
        return LearnerVideoImportResponse(
            command_status=admitted.command_status,
            item=self._detail(current_user.id, admitted.association, admitted.video),
        )

    def _charge_import(self, current_user: CurrentUser, video: Video) -> None:
        """O12: a video nobody has prepared yet costs AI work, so it spends the learner's budget."""
        if video.learning_status == "ready":
            return
        decision = self.import_budget.charge(user_id=current_user.id, video_id=video.id)
        if decision.allowed:
            return
        wait = None
        if decision.reset_at is not None:
            wait = max(1, int((decision.reset_at - datetime.now(UTC)).total_seconds()))
        raise LearnerLibraryError(
            f"You have imported {decision.used} new videos recently, which is the limit for now. "
            "Videos that are already prepared are not counted. Please try again later.",
            status_code=429, code="new_video_budget_exhausted", retry_after_seconds=wait,
        )

    def _admit(self, **parameters):
        try:
            return self.work_intents.admit(**parameters)
        except ContentWorkBackpressure as exc:
            raise LearnerLibraryError("Content is busy. Try again later.",
                status_code=503, code="content_backlog_full") from exc

    def _association_for_user(self, current_user: CurrentUser, library_item_id: UUID):
        association = self.library.get_for_user(
            library_item_id=library_item_id,
            user_id=current_user.id,
        )
        if association is None:
            raise LearnerLibraryError(
                "Library item not found.",
                status_code=404,
                code="library_item_not_found",
            )
        return association

    def _video(self, video_id: UUID) -> Video:
        video = self.videos.get_by_id(video_id)
        if video is None:
            raise LearnerLibraryError(
                "Library item not found.",
                status_code=404,
                code="library_item_not_found",
            )
        return video

    def _dispatch_best_effort(self, intent_id: UUID | None) -> None:
        if intent_id is None:
            return
        try:
            self.dispatcher.dispatch(intent_id)
        except Exception:
            # Admission already committed: broker or dispatch-metadata failure
            # cannot turn accepted work into a failed/forgotten business state.
            logger.error("Content work immediate dispatch unavailable intent_id=%s", intent_id)

    def _detail(self, user_id: UUID, association, video: Video) -> LibraryVideoDetail:
        profile = None
        if self.preferences is not None and video.learning_status == "ready":
            try:
                profile = self.preferences.get_by_language_for_user(user_id=user_id,
                                                                     language_code=video.original_language_code)
            except Exception as exc:
                logger.warning("Library support language unavailable error=%s", type(exc).__name__)
        localized = self._local_preparations(user_id, [video.id]).get(video.id)
        summary = self._summary(association, video, profile.support_language_code if profile else None,
                                preparation=localized)
        transcript_available = bool(self.transcripts.list_for_video(video.id))
        return LibraryVideoDetail(
            **summary.model_dump(),
            description=video.description,
            transcript_available=transcript_available,
        )

    def _summary(self, association, video: Video, support_language: str | None,
                 *, preparation: dict | None = None) -> LibraryVideoSummary:
        practice_ready_elsewhere = (video.learning_status == "ready" and self.preferences is not None
                                    and (not support_language or video.learning_prepared_language_code != support_language))
        return LibraryVideoSummary(
            library_item_id=association.id,
            video_id=video.id,
            title=video.title,
            thumbnail_url=video.thumbnail_url,
            duration_ms=video.duration_ms,
            source=video.source,
            processing_status=_product_status(video.processing_status),
            learning_status=(LearningPreparationStatus(preparation["status"]) if preparation else
                             LearningPreparationStatus.NOT_STARTED if practice_ready_elsewhere
                             else LearningPreparationStatus(video.learning_status)),
            learning_object_count=(preparation["usable_count"] if preparation else
                                   0 if practice_ready_elsewhere else video.learning_object_count),
            learning_prepared_language_code=(preparation["support_language_code"] if preparation else
                                             video.learning_prepared_language_code),
            language_code=video.original_language_code,
            added_at=association.created_at,
            failure=_safe_failure(video),
        )


def _product_status(status: str) -> ProductVideoProcessingStatus:
    if status == "pending":
        return ProductVideoProcessingStatus.PENDING
    if status == "processing":
        return ProductVideoProcessingStatus.PROCESSING
    if status in {"transcript_ready", "learning_objects_ready"}:
        return ProductVideoProcessingStatus.READY
    if status == "failed":
        return ProductVideoProcessingStatus.FAILED
    raise LearnerLibraryError(
        "Video processing state is unavailable.",
        status_code=503,
        code="processing_state_unavailable",
    )


def _safe_failure(video: Video) -> LibraryVideoFailure | None:
    if video.processing_status != "failed":
        return None
    try:
        code = ContentProcessingFailureCode(
            video.processing_error_code or ContentProcessingFailureCode.PROCESSING_FAILED.value
        )
    except ValueError:
        code = ContentProcessingFailureCode.PROCESSING_FAILED
    return LibraryVideoFailure(
        code=code,
        retryable=video.processing_retryable,
        message=FAILURE_MESSAGES[code],
    )
