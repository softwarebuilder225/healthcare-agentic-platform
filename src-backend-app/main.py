import logging
from contextlib                 import asynccontextmanager
from fastapi                    import FastAPI
from fastapi.middleware.cors    import CORSMiddleware
from fastapi.middleware.gzip    import GZipMiddleware

# Import routers
from protocol.protocol_routes           import protocol_router


from common.db.lifecycle                import lifespan as db_lifespan
from common.models.api_models           import StandardResponse, ErrorResponse
from common.llm.config                  import initialize_llm_config
from common.utils.utils_sentry          import initialize_fastapi_backend_sentry
from common.utils.config_settings       import get_settings

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Get application settings
settings = get_settings()

# Initialize Sentry with environment from settings only if not running locally
if not settings.RUN_LOCAL:
    logger.info(f"Initializing Sentry in {settings.STAGE} environment")
    initialize_fastapi_backend_sentry(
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

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

# ------------------------------------
# INCLUDE ALL ROUTERS HERE
# ------------------------------------
app.include_router(protocol_router          , prefix="/protocol"            , tags=["protocol"])

# Root endpoint
@app.get("/")
async def root():
    return {"message": "Welcome to Kitsa.com Agentic Platform Backend API"}

# Health check endpoint
@app.get("/health")
async def health_check():
    return {"status": "ok"}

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