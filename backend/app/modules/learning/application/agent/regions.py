"""Read learner-owned study region context and validate links to it."""
from uuid import UUID

from app.kernel.region_ids import split_region_id
from app.modules.content.contracts import MAX_REGION_SEGMENTS, select_original_track
from app.modules.learning.application.agent.ports import RegionTarget
from app.modules.learning.domain.companion import RegionLine, StudyRegionContext


class StudyRegions:
    """M1 S3: read-only adapter over the learner's saved study region (content data).

    Rechecks Library ownership, resolves the current original transcript and returns the region's
    lines only when the stored range still matches it, like the workspace view does.
    """

    def __init__(self, *, workspaces, library, videos, transcripts, segments):
        self.workspaces = workspaces
        self.library = library
        self.videos = videos
        self.transcripts = transcripts
        self.segments = segments

    def for_learner(self, user_id: UUID, library_item_id: UUID) -> StudyRegionContext | None:
        association = self.library.get_for_user(library_item_id=library_item_id, user_id=user_id)
        state = self.workspaces.get_for_user(library_item_id=library_item_id, user_id=user_id) if association else None
        if (state is None or state.region_transcript_id is None
                or state.region_start_segment_id is None or state.region_end_segment_id is None):
            return None
        video = self.videos.get_by_id(association.video_id)
        track = (select_original_track(self.transcripts.list_for_video(video.id), video.original_language_code)
                 if video else None)
        if track is None or track.id != state.region_transcript_id:
            return None
        rows = sorted(self.segments.list_for_transcript(track.id), key=lambda row: row.sequence_number)
        index = {row.id: position for position, row in enumerate(rows)}
        first, last = index.get(state.region_start_segment_id), index.get(state.region_end_segment_id)
        if first is None or last is None or last < first or last - first + 1 > MAX_REGION_SEGMENTS:
            return None
        lines = tuple(RegionLine(ref=f"s{number}", segment_id=str(row.id), start_ms=row.start_ms,
                                 end_ms=row.end_ms, text=row.text)
                      for number, row in enumerate(rows[first:last + 1], start=1))
        return StudyRegionContext(
            lines=lines, before=rows[first - 1].text if first > 0 else None,
            after=rows[last + 1].text if last + 1 < len(rows) else None,
        )


class VideoRegions:
    """Checks a study region the agent wants to open: an own Library video, and a region whose two ends are sentences
    of its current original transcript, in order and within the length a region may have. Read-only."""

    def __init__(self, *, library, videos, transcripts, segments):
        self.library, self.videos, self.transcripts, self.segments = library, videos, transcripts, segments

    def check(self, user_id, library_item_id, region_id: str):
        ends = split_region_id(region_id)
        association = self.library.get_for_user(library_item_id=library_item_id, user_id=user_id) if ends else None
        video = self.videos.get_by_id(association.video_id) if association is not None else None
        track = (select_original_track(self.transcripts.list_for_video(video.id), video.original_language_code)
                 if video else None)
        if track is None:
            return None
        start, end = (self.segments.get_by_id(segment_id) for segment_id in ends)
        if (start is None or end is None or not start.transcript_id == end.transcript_id == track.id
                or end.sequence_number < start.sequence_number
                or end.sequence_number - start.sequence_number + 1 > MAX_REGION_SEGMENTS):
            return None
        return RegionTarget(title=" ".join((video.title or "").split())[:200] or None, start_ms=start.start_ms)
