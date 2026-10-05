from uuid import UUID

from pydantic import BaseModel

from app.domain.models.learner import Assessment
from app.platform.persistence import V3Repository


class AuthoritativeAssessmentWrite(BaseModel):
    assessment: Assessment
    created: bool


class AssessmentRepository(V3Repository):
    table_name = "assessments"

    def get_first_for_attempt(self, attempt_id: UUID) -> Assessment | None:
        result = (
            self.table()
            .select("*")
            .eq("attempt_id", str(attempt_id))
            .order("created_at")
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return Assessment(**rows[0]) if rows else None

    def insert(self, data: dict) -> Assessment:
        result = self.table().insert(data).execute()
        return Assessment(**result.data[0])

    def insert_authoritative_for_attempt(self, data: dict) -> AuthoritativeAssessmentWrite:
        attempt_id = UUID(str(data["attempt_id"]))
        try:
            return AuthoritativeAssessmentWrite(assessment=self.insert(data), created=True)
        except Exception:
            existing = self.get_first_for_attempt(attempt_id)
            if existing is not None:
                return AuthoritativeAssessmentWrite(assessment=existing, created=False)
            raise
