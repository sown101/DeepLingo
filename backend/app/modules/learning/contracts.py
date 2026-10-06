"""Public surface of the learning module (ADR-015).

Transitional: the activity/session part of learning is not migrated yet, so these
names are re-exported from their current locations. When it moves, only this
file's imports change.
"""
from app.domain.models.activity_execution import (
    ActivityExecutionResult,
    ClozeExecution,
    DictationExecution,
    MCQExecution,
    NoticeExecution,
    SentenceBuildExecution,
    TranslationExecution,
    WatchExecution,
)
from app.domain.models.activity_generation import (
    ActivityGenerationRequest,
    ActivityGenerationResult,
    GeneratedActivity,
    ProductionSemanticTarget,
    TranslationSemanticTarget,
)
from app.domain.models.activity_persistence import (
    ActivityPersistenceResult,
    ActivityPersistenceStatus,
    PersistActivityRequest,
)
from app.domain.models.activity_validation import ActivityValidationResult, ActivityValidationStatus
from app.domain.models.audio import AudioContext
from app.domain.models.learner import LearningSession, SessionActivity
from app.domain.services.activity_execution import ActivityExecutionError
from app.domain.services.activity_generation import ActivityGenerationError
from app.domain.services.activity_persistence import ActivityPersistenceError, validate_canonical_materialization
from app.domain.services.activity_validation import ActivityValidationError
from app.domain.services.audio_context import resolve_source_audio_context
