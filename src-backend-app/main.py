from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

# Import routers
from protocol.protocol_routes               import protocol_router
from general.general_routes                 import general_router
from document.routes                        import document_router
from manage.manage_routes                   import manage_router
from site_selection.site_selection_routes   import site_selection_router
from my_trials.my_trials_routes             import my_trials_router

from common.db.lifecycle import lifespan as db_lifespan
from common.models.api_models import StandardResponse, ErrorResponse
from common.llm.config import initialize_llm_config
from common.utils.utils_sentry import initialize_fastapi_agentic_platform_sentry
from common.utils.config_settings import get_settings
from common.auth.config import get_auto_refresh_config, is_auto_refresh_enabled

# Centralized logging - no need to define logger anymore!
from common.utils.utils_logging import setup_logging, logger

# Get application settings
settings = get_settings()

# Setup centralized logging based on environment
setup_logging()
logger.info(f"Starting Kitsa Agentic Platform API in {settings.STAGE} environment")

# Initialize Sentry with environment from settings only if not running locally
if not settings.RUN_LOCAL:
    logger.info(f"Initializing Sentry in {settings.STAGE} environment")
    initialize_fastapi_agentic_platform_sentry(
        env=settings.STAGE, 
        traces_sample_rate=1.0 if settings.STAGE == "development" else 0.2
    )
else:
    logger.info("Skipping Sentry initialization in local development mode")

# Combined lifespan manager
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize LLM configuration
    try:
        logger.info("Initializing LLM configuration")
        initialize_llm_config()
        logger.info("LLM configuration initialized successfully")
    except Exception as e:
        logger.error(f"Error initializing LLM configuration: {e}")
        # Don't raise - allow app to start even if LLM config fails
    
    # Use the existing database lifespan manager
    # This properly handles DB init and cleanup without duplication
    async with db_lifespan(app):
        # Store Redis availability in the app state
        try:
            from common.cache.redis_config import get_redis_client
            redis = await get_redis_client()
            await redis.ping()
            app.state.redis_available = True
            logger.info("Redis is available")
        except Exception as e:
            app.state.redis_available = False
            logger.warning(f"Redis is not available - some features may be degraded: {str(e)}")
        
        # Initialize agent cache (requires DB to be ready)
        try:
            logger.info("Initializing agent configuration cache...")
            from protocol.utils.cached_agent_service import initialize_agent_cache
            from common.db.session import get_async_session
            
            async with get_async_session() as db:
                await initialize_agent_cache(db)
            logger.info("✅ Agent cache initialized successfully")
        except Exception as e:
            logger.error(f"❌ Failed to initialize agent cache: {e}")
            # Don't raise - allow app to start but agents may be slower
            
        logger.info("Application startup complete")
        yield  # This yields control to FastAPI
    
    # This runs after FastAPI is shutting down and after db_lifespan has cleaned up
    logger.info("Application shutdown complete")

# Create FastAPI application with combined lifespan
app = FastAPI(
    title="Kitsa Agentic Platform API",
    description="Backend API for Kitsa Agentic Platform",
    version="1.0.0",
    lifespan=lifespan,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    }
)

# Add GZIP middleware - should be added before other middleware
app.add_middleware(
    GZipMiddleware,
    minimum_size=1000  # Only compress responses that are bigger than this (in bytes)
)

# Add Auto Token Refresh Middleware - should be added early in the middleware stack
# Only add if auto refresh is enabled
if is_auto_refresh_enabled():
    from common.auth.middleware import AutoTokenRefreshMiddleware
    auto_refresh_config = get_auto_refresh_config(environment=settings.STAGE)
    app.add_middleware(
        AutoTokenRefreshMiddleware,
        refresh_window_seconds=auto_refresh_config["refresh_window_seconds"],
        excluded_paths=auto_refresh_config["excluded_paths"]
    )
    logger.info(f"Auto token refresh middleware enabled for {settings.STAGE} environment")
else:
    logger.info("Auto token refresh middleware disabled")

# Add CORS middleware with environment-specific origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,  # Environment-specific allowed origins
    allow_credentials=True,               # Required for cookie-based auth
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=[
        "Authorization", 
        "Content-Type", 
        "Accept", 
        "Origin", 
        "User-Agent",
        "X-Requested-With",
        "X-CSRF-Token",
        # Add headers for real client forwarding
        "X-Forwarded-For",
        "X-Real-IP", 
        "X-Client-IP",
        "X-Forwarded-Proto",
        "X-Forwarded-Host",
        "X-User-Agent"
    ],
    expose_headers=["Set-Cookie"],        # Allow frontend to see cookies
    max_age=600,                         # Cache preflight requests for 10 minutes
)

# ------------------------------------
# INCLUDE ALL ROUTERS HERE
# ------------------------------------
app.include_router(general_router                   , prefix="/general"         , tags=["general"])
app.include_router(document_router                  , prefix="/document"        , tags=["document"])
app.include_router(protocol_router                  , prefix="/protocol"        , tags=["protocol"])
app.include_router(manage_router                    , prefix="/manage"          , tags=["manage"])
app.include_router(site_selection_router            , prefix="/site-selection"  , tags=["site-selection"])
app.include_router(my_trials_router                 , prefix="/my-trials"       , tags=["my-trials"])

# Include local routes only in local environment
if settings.RUN_LOCAL:
    from protocol.protocol_routes_local import local_router
    app.include_router(local_router, prefix="/protocol", tags=["local"])
    logger.info("🧪 Local routes enabled at /protocol/local/*")

@app.get("/")
async def root():
    return {"message": "Welcome to Kitsa.com Agentic Platform Backend API"}

@app.get("/health")
async def health_check():
    return {"status": "ok", "environment": settings.STAGE}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app", 
        host="0.0.0.0", 
        port=8000, 
        reload=True,
        timeout_keep_alive=30,  # Increased from default 5s to allow longer queries
        limit_concurrency=150,  # Limit concurrent connections to prevent overloading DB
        backlog=200             # Connection queue size
    )
