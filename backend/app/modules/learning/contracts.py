"""Public surface of the learning module (ADR-015)."""
from app.modules.learning.application.views import (
    ActivityExecutionResult,
    ClozeExecution,
    DictationExecution,
    MCQExecution,
    NoticeExecution,
    SentenceBuildExecution,
    TranslationExecution,
    WatchExecution,
)
from app.modules.learning.domain.activity import (
    ActivityGenerationRequest,
    ActivityGenerationResult,
    GeneratedActivity,
    ProductionSemanticTarget,
    TranslationSemanticTarget,
)
from app.modules.learning.domain.persistence import (
    ActivityPersistenceResult,
    ActivityPersistenceStatus,
    PersistActivityRequest,
)
from app.modules.learning.domain.validation import (
    ActivityValidationResult,
    ActivityValidationStatus,
)
from app.modules.learning.domain.audio import AudioContext
from app.modules.learning.domain.session import LearningSession, SessionActivity
from app.modules.learning.application.execution import (
    CLOSED_ACTIVITY_STATUSES,
    ActivityClosedError,
    ActivityExecutionError,
    takes_no_answer,
)
from app.modules.learning.domain.activity_builders import ActivityGenerationError
from app.modules.learning.application.persistence import (
    ActivityPersistenceError,
    validate_canonical_materialization,
)
from app.modules.learning.application.validation import ActivityValidationError
from app.modules.learning.domain.audio_context import resolve_source_audio_context
