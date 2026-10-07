from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.bootstrap.wiring.identity import get_jwt_verifier
from app.modules.identity.application.ports import TokenVerifier
from app.modules.identity.domain.errors import AuthenticationError
from app.modules.identity.domain.principal import CurrentUser


bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    verifier: TokenVerifier = Depends(get_jwt_verifier),
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials.strip()
    if token.count(".") != 2:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        # Verification may call the auth server; keep it off the event loop.
        return await run_in_threadpool(verifier.verify, token)
    except AuthenticationError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_authenticated_user(
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    return current_user


def assert_user_owns_resource(current_user: CurrentUser, owner_id: UUID | str) -> None:
    if str(current_user.id) != str(owner_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden",
        )


def require_content_ingestor(
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    app_metadata = current_user.claims.get("app_metadata") or {}
    roles = app_metadata.get("roles") or []
    if (
        app_metadata.get("content_ingestion") is True
        or app_metadata.get("role") in {"admin", "content_ingestor"}
        or "admin" in roles
        or "content_ingestor" in roles
    ):
        return current_user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Content ingestion is not allowed for this user",
    )


def require_self_scoped_user(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    # Retired compatibility input: reject even matching/empty/repeated values.
    # Identity still comes exclusively from the verified CurrentUser.
    if "user_id" in request.query_params:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="user_id is not accepted; identity comes from authentication",
        )
    return current_user
