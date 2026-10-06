from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.modules.identity.api.dependencies import require_content_ingestor
from app.modules.identity.contracts import CurrentUser
from app.modules.content.domain.knowledge import (
    LearningObjectEnrichmentRequest,
    LearningObjectEnrichmentResult,
)
from app.modules.content.application.enrichment import (
    LearningObjectEnrichmentError,
    LearningObjectEnrichmentService,
)
from app.bootstrap.wiring.content import get_learning_object_enrichment_service

router = APIRouter()


@router.post("/learning-objects/{learning_object_id}/enrich", response_model=LearningObjectEnrichmentResult)
async def enrich_learning_object(
    learning_object_id: UUID,
    request: LearningObjectEnrichmentRequest,
    current_user: CurrentUser = Depends(require_content_ingestor),
    service: LearningObjectEnrichmentService = Depends(get_learning_object_enrichment_service),
) -> LearningObjectEnrichmentResult:
    _ = current_user
    try:
        result = service.enrich(
            learning_object_id,
            target_language_code=request.target_language_code,
            force=request.force,
        )
    except LearningObjectEnrichmentError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="LearningObject not found")
    return result

