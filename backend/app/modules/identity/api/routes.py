from fastapi import APIRouter, Depends

from app.modules.identity.api.dependencies import get_current_user
from app.modules.identity.domain.principal import CurrentUser

router = APIRouter()


@router.get("/me", response_model=CurrentUser)
async def read_current_user(
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    return current_user
