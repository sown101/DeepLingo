"""Public surface of the learning module."""
from app.modules.learning.application.views import (
    ActivityExecutionResult,
    ClozeExecution,
    DictationExecution,
    MCQExecution,
    NoticeExecution,
    WatchExecution,
)
from app.modules.learning.domain.activity import (
    ActivityGenerationRequest,
    ActivityGenerationResult,
    GeneratedActivity,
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
from app.modules.learning.domain.quick_review import (
    QuickReviewQuestionUnavailable,
    pick_meaning_distractors,
    plain_dictionary_example,
    usable_distractor_meaning,
)
from app.modules.learning.application.speaking_ports import SpeakingPracticeError
from app.modules.learning.domain.speech_audio import SpeechAudioError, parse_wav
