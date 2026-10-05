import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

# Core
from app.core.config import settings
from app.core.logging import setup_logging

# Routers
from app.features.videos.router import router as videos_router
from app.features.subtitles.router import router as subtitles_router
from app.features.channels.router import router as channels_router
from app.api.routers.v3_foundation import router as v3_foundation_router
from app.api.routers.v3_content import router as v3_content_router
from app.api.routers.v3_extraction import router as v3_extraction_router
from app.api.routers.v3_resolution import router as v3_resolution_router
from app.api.routers.v3_learning_objects import router as v3_learning_objects_router
from app.api.routers.v3_learner import router as v3_learner_router
from app.api.routers.v3_mastery import router as v3_mastery_router
from app.api.routers.v3_library import router as v3_library_router
from app.api.routers.v3_video_playback import router as v3_video_playback_router
from app.api.routers.v3_video_learning import router as v3_video_learning_router
from app.api.routers.v3_speaking import router as v3_speaking_router

# Exceptions
from app.features.videos.exceptions import (
    VideoDownloadError, 
    VideoNotFoundException
)

import logging

# Setup logging
setup_logging()
logger = logging.getLogger(__name__)

# Create app
app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    description="API học tiếng Anh qua YouTube với AI",
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS Middleware — browser (Web) boundary.
#
# The Web client authenticates with "Authorization: Bearer" only; no cookies
# are involved, so credentialed CORS is neither needed nor enabled. Origins
# are explicit and configuration-driven (BACKEND_CORS_ORIGINS, comma
# separated). When unset, a narrow local-development default keeps the
# Vite dev server workflow working; wildcard origins are never a default.
def cors_middleware_kwargs(origin_setting: str) -> dict:
    configured = [
        origin.strip()
        for origin in origin_setting.split(",")
        if origin.strip()
    ]
    return {
        "allow_origins": configured or ["http://localhost:5173", "http://127.0.0.1:5173"],
        "allow_credentials": False,
        "allow_methods": ["GET", "POST", "PUT", "OPTIONS"],
        "allow_headers": ["Accept", "Content-Type", "Authorization"],
    }


app.add_middleware(CORSMiddleware, **cors_middleware_kwargs(settings.BACKEND_CORS_ORIGINS))


@app.middleware("http")
async def log_request_lifecycle(request: Request, call_next):
    started = time.perf_counter()
    logger.info("HTTP start %s %s", request.method, request.url.path)
    try:
        response = await call_next(request)
    except Exception:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.exception(
            "HTTP error %s %s after %.1fms",
            request.method,
            request.url.path,
            elapsed_ms,
        )
        raise
    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "HTTP end %s %s -> %s in %.1fms",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response

# Health checks
@app.get("/")
async def root():
    return {
        "status": "Running",
        "environment": settings.ENVIRONMENT,
        "message": "DeepLingo API is alive! 🚀",
        "version": "1.0.0"
    }

@app.get("/health")
async def health_check():
    """Kiểm tra tình trạng các services"""
    from app.db.supabase import supabase_client
    from app.db.neo4j import neo4j_client
    
    return {
        "status": "healthy",
        "services": {
            "supabase": "connected" if supabase_client.is_connected() else "disconnected",
            "neo4j": "connected" if neo4j_client.is_connected() else "disconnected",
        },
        "environment": settings.ENVIRONMENT
    }

# Include routers
app.include_router(
    videos_router,
    prefix=f"{settings.API_V1_STR}/videos",
    tags=["Videos"]
)

app.include_router(
    subtitles_router,
    prefix=f"{settings.API_V1_STR}/subtitles",
    tags=["Subtitles"]
)

app.include_router(
    channels_router,
    prefix=f"{settings.API_V1_STR}/channels",
    tags=["Channels"]
)

app.include_router(
    v3_foundation_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Foundation"]
)

app.include_router(
    v3_content_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Content"]
)

app.include_router(
    v3_extraction_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Extraction"]
)

app.include_router(
    v3_resolution_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Knowledge Resolution"]
)

app.include_router(
    v3_learning_objects_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Learning Objects"]
)

app.include_router(
    v3_learner_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Learner Model"]
)

app.include_router(
    v3_mastery_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Mastery"]
)

app.include_router(
    v3_library_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Learner Library"]
)
app.include_router(
    v3_video_playback_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Video Playback"],
)
app.include_router(
    v3_video_learning_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Video Learning"],
)
app.include_router(
    v3_speaking_router,
    prefix=f"{settings.API_V1_STR}/v3",
    tags=["v3 Speaking Practice"],
)

# Exception Handlers
@app.exception_handler(VideoNotFoundException)
async def video_not_found_handler(request: Request, exc: VideoNotFoundException):
    logger.warning(f"Video not found: {exc}")
    return JSONResponse(
        status_code=404,
        content={
            "error": "VideoNotFound",
            "message": str(exc) or "Video không tìm thấy"
        }
    )

@app.exception_handler(VideoDownloadError)
async def video_download_error_handler(request: Request, exc: VideoDownloadError):
    logger.error(f"Video download error: {exc}")
    return JSONResponse(
        status_code=503,
        content={
            "error": "VideoDownloadError",
            "message": "Không thể tải video. Vui lòng thử lại"
        }
    )

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled error: {exc}", exc_info=True)
    
    return JSONResponse(
        status_code=500,
        content={
            "error": "InternalServerError",
            "message": "Lỗi hệ thống" if settings.ENVIRONMENT == "production" else str(exc)
        }
    )

# Startup event
@app.on_event("startup")
async def startup_event():
    logger.info("=" * 50)
    logger.info(f"🚀 Starting {settings.PROJECT_NAME}")
    logger.info(f"📍 Environment: {settings.ENVIRONMENT}")
    logger.info(f"🌐 API Docs: http://localhost:{settings.PORT}/docs")
    logger.info("=" * 50)

# Shutdown event
@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Shutting down...")
    from app.db.neo4j import neo4j_client
    neo4j_client.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.PORT,
        reload=True if settings.ENVIRONMENT == "development" else False
    )
