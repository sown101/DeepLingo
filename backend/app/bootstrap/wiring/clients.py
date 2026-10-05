from fastapi import HTTPException, status

from app.platform.supabase import supabase_service


def service_client():
    """Service-role Supabase client for request-scoped wiring, or 503 when unconfigured."""
    if supabase_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase service client is not configured",
        )
    return supabase_service
