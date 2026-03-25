from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

# Core
from app.core.config import settings
from app.core.logging import setup_logging

# Routers
from app.features.videos.router import router as videos_router
from app.features.subtitles.router import router as subtitles_router
from app.features.library.router import router as library_router
from app.features.vocabulary.router import router as vocabulary_router
from app.features.channels.router import router as channels_router
from app.features.shadowing.router import router as shadowing_router
from app.features.dictionary.router import router as dictionary_router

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

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # TODO: Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
    library_router,
    prefix=f"{settings.API_V1_STR}/library",
    tags=["Library"]
)

app.include_router(
    vocabulary_router,
    prefix=f"{settings.API_V1_STR}/vocabulary",
    tags=["Vocabulary"]
)

app.include_router(
    channels_router,
    prefix=f"{settings.API_V1_STR}/channels",
    tags=["Channels"]
)

app.include_router(
    shadowing_router,
    prefix=f"{settings.API_V1_STR}/shadowing",
    tags=["Shadowing"]
)

app.include_router(
    dictionary_router,
    prefix=f"{settings.API_V1_STR}/dictionary",
    tags=["Dictionary"]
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