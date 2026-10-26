"""Public surface of the assessment module (ADR-015)."""
from app.modules.assessment.domain.evidence_policy import resolve_activity_policy
from app.modules.assessment.domain.models import Attempt, GradedAnswer
from app.modules.assessment.domain.policy import ActivityEvidencePolicy
