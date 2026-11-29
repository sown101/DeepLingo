"""The result of one study region: what the learner did there, read back from the learning log.

Nothing here is stored or scored: it sums the learner's own log rows whose source is this region.
"""
from uuid import UUID

from app.kernel.region_ids import split_region_id
from app.modules.activity.contracts import RegionResult, region_result
from app.modules.learning.application.practice_log import PracticeLogError


class RegionResultService:
    def __init__(self, *, library=None, activity=None, read_totals=None):
        self.library = library
        self.activity = activity
        self.read_totals = read_totals

    def result(self, user, library_item_id: UUID, region: str) -> RegionResult:
        ends = split_region_id(region)
        if ends is None:
            raise PracticeLogError(422, "region_invalid", "That part is not valid.")
        if self.read_totals is not None:
            result = self.read_totals(user.id, library_item_id, *ends)
            if result.get("status") == "library_item_not_found":
                raise PracticeLogError(404, "library_item_not_found", "Library item not found.")
            if result.get("status") == "region_not_found":
                raise PracticeLogError(404, "region_not_found", "That part was not found on this video.")
            return RegionResult.model_validate(result)
        if self.library.get_for_user(library_item_id=library_item_id, user_id=user.id) is None:
            raise PracticeLogError(404, "library_item_not_found", "Library item not found.")
        return region_result(region, self.activity.for_source(user.id, source_type="video_region", source_id=region))
