from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

# Import routers
from general.general_routes                 import general_router
from document.document_routes                  import document_router
from kitsa_admin.kitsa_admin_routes         import kitsa_admin_router
from site_selection.site_selection_routes   import site_selection_router
from my_trials.my_trials_routes             import my_trials_router
from _websocket.websocket_routes            import websocket_router
from kscribe.kscribe_routes                 import kscribe_router

from common.db.multi_db_lifecycle import multi_db_lifespan
from common.models.api_models import StandardResponse, ErrorResponse
from common.llm.config import initialize_llm_config
from common.utils.utils_sentry import initialize_fastapi_agentic_platform_sentry
from common.utils.config_settings import get_settings
from common.auth.config import get_auto_refresh_config, is_auto_refresh_enabled
from common.security import (
    SecurityHeadersMiddleware,
    SecurityHeadersConfig,
    get_security_headers_for_cors,
    RateLimitMiddleware,
    BotDetectionMiddleware,
    AuthContextMiddleware
)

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
    
    # Use multi-database lifespan manager
    # This initializes BOTH website and portal databases
    async with multi_db_lifespan(app, db_types=["website", "portal"]):
        # Store Redis availability in the app state
        try:
            from common.cache.redis_config import get_redis_client
            redis = await get_redis_client(valkey_id="1")
            await redis.ping()
            app.state.redis_available = True
            logger.info("Redis is available")
        except Exception as e:
            app.state.redis_available = False
            logger.warning(f"Redis is not available - some features may be degraded: {str(e)}")
        
        # Initialize WebSocket Redis Pub/Sub listener
        try:
            from common.utils.utils_websocket import websocket_manager
            logger.info("Starting WebSocket Redis Pub/Sub listener...")
            await websocket_manager.start_pubsub_listener()
            logger.info("WebSocket Redis Pub/Sub listener started successfully")
        except Exception as e:
            logger.error(f"Error starting WebSocket Pub/Sub listener: {e}")
            # Don't raise - allow app to start even if pub/sub fails
        
        # Initialize agent cache (requires DB to be ready)
        try:
            logger.info("Initializing agent configuration cache...")
            from my_trials._util.cached_agent_service import initialize_agent_cache
            from common.db.multi_db_dependencies import get_portal_db
            
            # Use portal database for agent cache (agent_master lives in my_trials schema)
            async for db in get_portal_db():
                await initialize_agent_cache(db)
                break
            logger.info("✅ Agent cache initialized successfully")
        except Exception as e:
            logger.error(f"❌ Failed to initialize agent cache: {e}")
            # Don't raise - allow app to start but agents may be slower
            
        logger.info("Application startup complete")
        yield  # This yields control to FastAPI
    
    # Shutdown: Clean up WebSocket connections gracefully
    try:
        logger.info("Starting graceful WebSocket shutdown...")
        from common.utils.utils_websocket import websocket_manager
        await websocket_manager.graceful_shutdown()
        logger.info("WebSocket shutdown complete")
    except Exception as e:
        logger.error(f"Error during WebSocket shutdown: {e}")
    
    # This runs after FastAPI is shutting down and after multi_db_lifespan has cleaned up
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

# CRITICAL: Add Auth Context Middleware FIRST
# This extracts JWT authentication and sets request.state.user_context
# so downstream middleware (rate limiting, bot detection) can identify authenticated users
app.add_middleware(AuthContextMiddleware)
logger.info("Authentication context middleware enabled")

# Add Bot Detection Middleware - should be early to block bots before processing
# Strict mode can be enabled in production for more aggressive blocking
bot_strict_mode = settings.STAGE in ["dev", "prd", "stg"]
app.add_middleware(
    BotDetectionMiddleware,
    redis_available_checker=lambda: getattr(app.state, 'redis_available', False),
    strict_mode=bot_strict_mode
)
logger.info(f"Bot detection middleware enabled (strict_mode={bot_strict_mode})")

# Add Rate Limiting Middleware - protects against scraping and abuse
# Set the app instance so middleware can access routes
RateLimitMiddleware.set_app(app)
app.add_middleware(
    RateLimitMiddleware,
    redis_available_checker=lambda: getattr(app.state, 'redis_available', False)
)
logger.info("Rate limiting middleware enabled with authenticated user detection")

# Add Security Headers middleware for comprehensive security protection
# Get environment-specific configuration
if settings.STAGE == "dev":
    security_config = SecurityHeadersConfig.get_development_config()
else:  # Use balanced config to avoid breaking legitimate functionality
    # Strict config can break: image loading, iframes, CORS, third-party integrations
    security_config = SecurityHeadersConfig.get_balanced_config()

app.add_middleware(SecurityHeadersMiddleware, **security_config)
logger.info(f"Comprehensive security headers middleware enabled for {settings.STAGE} environment")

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

# Add CORS middleware with enhanced security configuration
# CORS configuration varies by environment for security
if settings.STAGE == "dev":
    # Development: More permissive for local development
    cors_max_age = 86400  # 24 hours for dev convenience
    cors_methods = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"]
else:
    # Staging/Production: More restrictive
    cors_max_age = 7200   # 2 hours for tighter security
    cors_methods = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]

# Get security headers that should be exposed based on current environment
security_headers_for_cors = get_security_headers_for_cors(environment=settings.STAGE)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,  # Environment-specific allowed origins
    allow_credentials=True,               # Required for cookie-based auth
    allow_methods=cors_methods,
    allow_headers=[
        # Core authentication and content headers
        "Authorization", 
        "Content-Type", 
        "Accept", 
        "Origin", 
        "User-Agent",
        "X-Requested-With",
        "X-CSRF-Token",
        # Security headers for VAPT compliance
        "X-Forwarded-For",
        "X-Real-IP", 
        "X-Client-IP",
        "X-Forwarded-Proto",
        "X-Forwarded-Host",
        "X-User-Agent",
        # Custom context headers for media access (CloudFront compatible)
        "X-Org-Context",
        "X-User-Context",
        # Cache validation and control headers
        "If-None-Match",
        "If-Modified-Since",
        "Cache-Control",
        "Pragma",
        # Additional security headers
        "DNT",
        "X-Content-Type-Options",
        "X-Frame-Options"
    ],
    expose_headers=[
        # Application-specific headers
        "Set-Cookie",
        "X-Token-Refreshed",     # Allow frontend to detect token refresh
        "X-Token-Expires-In",    # Token expiration info
        # Rate limiting headers (now exposed)
        "X-RateLimit-Limit",     # Rate limit maximum
        "X-RateLimit-Remaining", # Rate limiting info
        "X-RateLimit-Reset",     # Rate limiting reset time
        "Retry-After",           # Retry after (for 429 responses)
        # Custom context headers for debugging/monitoring
        "X-Org-Context",
        "X-User-Context",
        # Cache-related headers
        "ETag",
        "Last-Modified",
        "Cache-Control",
        "Expires"
        # Security headers are automatically added below
    ] + security_headers_for_cors,  # Dynamically include enabled security headers
    max_age=cors_max_age,                # Environment-specific cache duration
)
logger.info(f"CORS middleware configured for {settings.STAGE} environment with {len(settings.CORS_ORIGINS)} allowed origins")
logger.info(f"Security headers exposed via CORS: {', '.join(security_headers_for_cors)}")

# ------------------------------------
# INCLUDE ALL ROUTERS HERE
# ------------------------------------
app.include_router(general_router                   , prefix="/general"         , tags=["general"])
app.include_router(document_router                  , prefix="/document"        , tags=["document"])
app.include_router(kitsa_admin_router               , prefix="/manage"          , tags=["manage", "kitsa_admin"])
app.include_router(site_selection_router            , prefix="/site-selection"  , tags=["site-selection"])
app.include_router(my_trials_router                 , prefix="/my-trials"       , tags=["my-trials"])
app.include_router(kscribe_router                   , prefix="/kscribe"         , tags=["kscribe"])
app.include_router(websocket_router                 , prefix="/ws"              , tags=["websocket"])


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
