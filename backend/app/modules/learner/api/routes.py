from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.bootstrap.wiring.learner import (
    get_companion_memory_service,
    get_learner_data_export_service,
    get_learner_model_service,
    get_mastery_summary_service,
    get_my_words_service,
)
from app.modules.identity.api.dependencies import (
    require_authenticated_user,
    require_self_scoped_user,
)
from app.modules.identity.contracts import CurrentUser
from app.modules.learner.application.companion_memory import (
    CompanionMemoryNoteView,
    CompanionMemoryService,
    CompanionMemoryView,
    MemoryEditError,
)
from app.modules.learner.application.data_export import LearnerDataExportService
from app.modules.learner.application.my_words import (
    MyWordsError,
    MyWordsService,
    MyWordsView,
    MyWordView,
    SaveWordRequest,
)
from app.modules.learner.application.word_targets import ActivationResult
from app.modules.learner.domain.word_targets import TargetStatus
from app.modules.learner.application.mastery_summary import (
    MAX_STRONGEST,
    MasterySummaryError,
    MasterySummaryService,
    MasterySummaryView,
)
from app.modules.learner.application.commands import (
    LearnerInitializationRequest,
    LearnerLanguageProfileUpdate,
)
from app.modules.learner.application.learner_model import LearnerModelError, LearnerModelService
from app.modules.learner.application.views import (
    LearnerInitializationResult,
    LearnerLanguageProfile,
)
from app.modules.learner.domain.models import LearnerSkillState, Profile

router = APIRouter()


@router.get("/learner/me/profile", response_model=Profile)
def get_learner_profile(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> Profile:
    profile = service.get_profile(current_user)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    return profile


@router.get("/learner/me/language-profile", response_model=LearnerLanguageProfile)
def get_learner_language_profile(
    current_user: CurrentUser = Depends(require_self_scoped_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> LearnerLanguageProfile:
    return service.get_language_profile(current_user)


@router.put("/learner/me/language-profile", response_model=LearnerLanguageProfile)
def update_learner_language_profile(
    request: LearnerLanguageProfileUpdate,
    current_user: CurrentUser = Depends(require_self_scoped_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> LearnerLanguageProfile:
    try:
        return service.update_language_profile(current_user, request)
    except LearnerModelError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/learner/me/skills", response_model=list[LearnerSkillState])
def list_learner_skill_states(
    language_code: str | None = Query(default=None),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> list[LearnerSkillState]:
    return service.list_skill_states(current_user, language_code=language_code)


@router.post("/learner/me/initialize", response_model=LearnerInitializationResult)
def initialize_learner_model(
    request: LearnerInitializationRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerModelService = Depends(get_learner_model_service),
) -> LearnerInitializationResult:
    try:
        return service.initialize(
            current_user,
            language_codes=request.language_codes,
            create_profile=request.create_profile,
        )
    except LearnerModelError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc



# --- Companion memory (ADR-018 phase 2): learner-owned, consent first ---------------------

class CompanionMemorySettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class CompanionMemoryNoteEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=400)


@router.get("/learner/me/companion/memory", response_model=CompanionMemoryView)
def read_companion_memory(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionMemoryService = Depends(get_companion_memory_service),
) -> CompanionMemoryView:
    return service.view(current_user.id)


@router.put("/learner/me/companion/memory/settings", response_model=CompanionMemoryView)
def update_companion_memory_settings(
    update: CompanionMemorySettingsUpdate,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionMemoryService = Depends(get_companion_memory_service),
) -> CompanionMemoryView:
    # Turning memory off deletes every stored note.
    return service.set_enabled(current_user.id, update.enabled)


@router.patch("/learner/me/companion/memory/{note_id}", response_model=CompanionMemoryNoteView)
def edit_companion_memory_note(
    note_id: UUID,
    update: CompanionMemoryNoteEdit,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionMemoryService = Depends(get_companion_memory_service),
) -> CompanionMemoryNoteView:
    # ADR-021 G3: the learner corrects a note; the server cleans and bounds the text.
    try:
        return service.edit(current_user.id, note_id, update.text)
    except MemoryEditError as exc:
        raise HTTPException(status_code=exc.status_code,
                            detail={"code": exc.code, "message": str(exc)}) from exc


@router.delete("/learner/me/companion/memory/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_companion_memory_note(
    note_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionMemoryService = Depends(get_companion_memory_service),
) -> None:
    if not service.delete_one(current_user.id, note_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail={"code": "memory_note_not_found", "message": "Note not found."})


@router.delete("/learner/me/companion/memory", status_code=status.HTTP_204_NO_CONTENT)
def delete_all_companion_memory(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: CompanionMemoryService = Depends(get_companion_memory_service),
) -> None:
    service.delete_all(current_user.id)



@router.get("/learner/me/export")
def export_learner_data(
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: LearnerDataExportService = Depends(get_learner_data_export_service),
) -> JSONResponse:
    """Everything stored about the signed-in learner, as a downloadable JSON file."""
    return JSONResponse(
        service.export(current_user.id),
        headers={"Content-Disposition": 'attachment; filename="deeplingo-my-data.json"',
                 "Cache-Control": "no-store"},
    )


@router.get("/learner/me/mastery-summary", response_model=MasterySummaryView)
def get_learner_mastery_summary(
    strongest: int = Query(default=5, ge=0, le=MAX_STRONGEST),
    language_code: str | None = Query(default=None, min_length=2, max_length=16),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: MasterySummaryService = Depends(get_mastery_summary_service),
) -> MasterySummaryView:
    """Stored mastery states for the signed-in learner. Read-only projection."""
    try:
        return service.summary(current_user, strongest_limit=strongest, language_code=language_code)
    except MasterySummaryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def _words_call(operation, *args):
    try:
        return operation(*args)
    except MyWordsError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": str(exc), **exc.extra}) from exc


@router.get("/learner/me/words", response_model=MyWordsView)
def list_my_words(
    language_code: str | None = Query(default=None, min_length=2, max_length=16),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: MyWordsService = Depends(get_my_words_service),
) -> MyWordsView:
    """ADR-020: the learner's saved and known words."""
    return _words_call(service.list, current_user, language_code)


@router.post("/learner/me/words", response_model=MyWordView)
def save_my_word(
    request: SaveWordRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: MyWordsService = Depends(get_my_words_service),
) -> MyWordView:
    """Saves a word the server resolves from a lookup, a dictionary sense or an occurrence.
    Saving never marks a word known and never changes mastery or review."""
    return _words_call(service.save, current_user, request)


class WordStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: TargetStatus


@router.put("/learner/me/words/{concept_id}/status", response_model=MyWordView)
def set_my_word_status(
    concept_id: UUID,
    update: WordStatusUpdate,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: MyWordsService = Depends(get_my_words_service),
) -> MyWordView:
    """L1a: learn it now (beyond the daily gate), pause it, or send it back to the backlog. A known word
    keeps its status; the server alone decides "known"."""
    return _words_call(service.set_status, current_user, concept_id, update.status)


@router.post("/learner/me/words/activate-today", response_model=ActivationResult)
def activate_words_today(
    language_code: str = Query(min_length=2, max_length=16),
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: MyWordsService = Depends(get_my_words_service),
) -> ActivationResult:
    """L1a: runs the daily gate now (it also runs when a Quick review starts). Idempotent per day."""
    return _words_call(service.activate_today, current_user, language_code)


@router.delete("/learner/me/words/{concept_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_word(
    concept_id: UUID,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: MyWordsService = Depends(get_my_words_service),
) -> None:
    _words_call(service.remove, current_user, concept_id)
