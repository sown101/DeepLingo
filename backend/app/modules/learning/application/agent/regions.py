"""Read learner-owned study region context and validate links to it."""
from uuid import UUID

from app.kernel.region_ids import split_region_id
from app.modules.content.contracts import RegionRejected, region_bounds, select_original_track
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
        bounds = _read_region(self.segments, track.id, state.region_start_segment_id, state.region_end_segment_id)
        if bounds is None:
            return None
        start, end = bounds
        first, last = start.sequence_number, end.sequence_number
        neighbors = {row.sequence_number: row for row in
                     self.segments.in_sequence_range(track.id, max(1, first - 1), last + 1)}
        if any(number not in neighbors for number in range(first, last + 1)):
            return None
        lines = tuple(RegionLine(ref=f"s{number - first + 1}", segment_id=str(neighbors[number].id),
                                 start_ms=neighbors[number].start_ms, end_ms=neighbors[number].end_ms,
                                 text=neighbors[number].text)
                      for number in range(first, last + 1))
        before, after = neighbors.get(first - 1), neighbors.get(last + 1)
        return StudyRegionContext(lines=lines, before=before.text if before else None,
                                  after=after.text if after else None)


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
        bounds = _read_region(self.segments, track.id, *ends)
        if bounds is None:
            return None
        return RegionTarget(title=" ".join((video.title or "").split())[:200] or None, start_ms=bounds[0].start_ms)


def _read_region(segments, transcript_id, start_id, end_id):
    start = segments.get_by_id(start_id)
    end = start if start_id == end_id else segments.get_by_id(end_id)
    if start is None or end is None or start.transcript_id != transcript_id:
        return None
    try:
        region_bounds(start, end)
    except RegionRejected:
        return None
    return start, end
