"""M1 S1 video workspace: per-Library-item watch position and study region.

Every read and write resolves the learner's own Library item -> Video -> current original
transcript first; segment IDs from the client are selectors checked against that transcript
version, never proof of access. Nothing here creates Attempts, Evidence, mastery or review.
"""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.modules.content.application.library import LearnerLibraryError
from app.modules.content.application.playback import original_track, owned_ready_video
from app.modules.content.application.store_ports import (
    LearnerVideoStore,
    LearnerVideoWorkspaceStore,
    TranscriptSegmentStore,
    VideoStore,
    VideoTranscriptStore,
)
from app.modules.content.domain.workspace import (
    MAX_POSITION_MS,
    LearnerVideoWorkspace,
    RegionRejected,
    clamp_position,
    region_bounds,
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WatchPositionRequest(_Strict):
    position_ms: StrictInt = Field(ge=0, le=MAX_POSITION_MS)


class StudyRegionRequest(_Strict):
    start_segment_id: UUID
    end_segment_id: UUID


class StudyRegionView(_Strict):
    transcript_id: UUID
    start_segment_id: UUID
    end_segment_id: UUID
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    segment_count: int = Field(ge=1)


class VideoWorkspaceView(_Strict):
    library_item_id: UUID
    position_ms: int | None = Field(default=None, ge=0)
    region: StudyRegionView | None = None
    updated_at: datetime | None = None


class VideoWorkspaceService:
    def __init__(
        self,
        *,
        library: LearnerVideoStore,
        videos: VideoStore,
        transcripts: VideoTranscriptStore,
        segments: TranscriptSegmentStore,
        workspaces: LearnerVideoWorkspaceStore,
    ):
        self.library = library
        self.videos = videos
        self.transcripts = transcripts
        self.segments = segments
        self.workspaces = workspaces

    def get(self, user, item_id: UUID) -> VideoWorkspaceView:
        video = owned_ready_video(self.library, self.videos, user, item_id)
        state = self.workspaces.get_for_user(library_item_id=item_id, user_id=user.id)
        return self._view(item_id, video, state)

    def save_position(self, user, item_id: UUID, request: WatchPositionRequest) -> VideoWorkspaceView:
        video = owned_ready_video(self.library, self.videos, user, item_id)
        state = self.workspaces.save_position(
            library_item_id=item_id, user_id=user.id,
            position_ms=clamp_position(request.position_ms, video.duration_ms),
        )
        return self._view(item_id, video, state)

    def save_region(self, user, item_id: UUID, request: StudyRegionRequest) -> VideoWorkspaceView:
        video = owned_ready_video(self.library, self.videos, user, item_id)
        track = original_track(self.transcripts, video)
        start = self._segment_of(track.id, request.start_segment_id)
        end = self._segment_of(track.id, request.end_segment_id)
        try:
            region_bounds(start, end)
        except RegionRejected as exc:
            raise LearnerLibraryError(str(exc), status_code=422, code="region_invalid") from exc
        state = self.workspaces.save_region(
            library_item_id=item_id, user_id=user.id, transcript_id=track.id,
            start_segment_id=start.id, end_segment_id=end.id,
        )
        return self._view(item_id, video, state)

    def _segment_of(self, transcript_id: UUID, segment_id: UUID):
        segment = self.segments.get_by_id(segment_id)
        if segment is None or segment.transcript_id != transcript_id:
            # Same answer for unknown, foreign and old-version segments.
            raise LearnerLibraryError(
                "This part of the transcript is not available. Reload the transcript.",
                status_code=409, code="region_unavailable",
            )
        return segment

    def _view(self, item_id: UUID, video, state: LearnerVideoWorkspace | None) -> VideoWorkspaceView:
        if state is None:
            return VideoWorkspaceView(library_item_id=item_id)
        return VideoWorkspaceView(
            library_item_id=item_id, position_ms=state.position_ms,
            region=self._region(video, state), updated_at=state.updated_at,
        )

    def _region(self, video, state: LearnerVideoWorkspace) -> StudyRegionView | None:
        """The stored region if it still matches the current transcript version, else none."""
        if state.region_transcript_id is None or state.region_start_segment_id is None \
                or state.region_end_segment_id is None:
            return None
        try:
            track = original_track(self.transcripts, video)
        except LearnerLibraryError:
            return None
        if track.id != state.region_transcript_id:
            return None
        try:
            start = self._segment_of(track.id, state.region_start_segment_id)
            end = self._segment_of(track.id, state.region_end_segment_id)
            start_ms, end_ms, count = region_bounds(start, end)
        except (LearnerLibraryError, RegionRejected):
            return None
        return StudyRegionView(
            transcript_id=track.id, start_segment_id=start.id, end_segment_id=end.id,
            start_ms=start_ms, end_ms=end_ms, segment_count=count,
        )
