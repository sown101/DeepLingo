from fastapi import APIRouter, Depends, HTTPException

from app.bootstrap.wiring.grammar_review import get_grammar_review_service
from app.modules.identity.api.dependencies import require_authenticated_user
from app.modules.identity.contracts import CurrentUser
from app.modules.learning.application.grammar_review import GrammarAnswerRequest, GrammarReviewError, GrammarReviewService

router = APIRouter()


@router.get("/learner/me/grammar-review", response_model=dict)
def grammar_review_catalog(
    level: str | None = None, topic_key: str | None = None, grammar_key: str | None = None,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: GrammarReviewService = Depends(get_grammar_review_service),
) -> dict:
    try:
        return service.catalog(current_user, level=level, topic_key=topic_key, grammar_key=grammar_key)
    except GrammarReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Grammar review is unavailable") from exc


@router.post("/learner/me/grammar-review/answers", response_model=dict)
def answer_grammar_review(
    body: GrammarAnswerRequest,
    current_user: CurrentUser = Depends(require_authenticated_user),
    service: GrammarReviewService = Depends(get_grammar_review_service),
) -> dict:
    try:
        return service.answer(current_user, body)
    except GrammarReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Grammar review is unavailable") from exc
