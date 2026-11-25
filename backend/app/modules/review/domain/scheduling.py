from datetime import datetime

from app.modules.review.domain.models import ReviewState


class FSRSTransition:
    def __init__(self, *, review_state: ReviewState, reviewed_at: datetime):
        self.review_state = review_state
        self.reviewed_at = reviewed_at
