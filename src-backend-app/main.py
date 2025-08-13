import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

# Import routers
from protocol.protocol_routes           import protocol_router
from general.general_routes             import general_router
from manage.manage_routes               import manage_router


from common.db.lifecycle import lifespan as db_lifespan
from common.models.api_models import StandardResponse, ErrorResponse
from common.llm.config import initialize_llm_config
from common.utils.utils_sentry import initialize_fastapi_backend_sentry
from common.utils.config_settings import get_settings

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Get application settings
settings = get_settings()

# Initialize Sentry
if not settings.RUN_LOCAL:
    logger.info(f"Initializing Sentry in {settings.STAGE} environment")
    initialize_fastapi_backend_sentry(
        env=settings.STAGE, 
        traces_sample_rate=1.0 if settings.STAGE == "development" else 0.2
    )
else:
    logger.info("Skipping Sentry initialization in local development mode")

# Lifespan manager
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    try:
        logger.info("Initializing LLM configuration")
        initialize_llm_config()
        logger.info("LLM configuration initialized successfully")
    except Exception as e:
        logger.error(f"Error initializing LLM configuration: {e}")
    
    async with db_lifespan(app):
        try:
            from common.cache.redis_config import get_redis_client
            redis = await get_redis_client()
            await redis.ping()
            app.state.redis_available = True
            logger.info("Redis is available")
        except Exception as e:
            app.state.redis_available = False
            logger.warning(f"Redis is not available: {str(e)}")
            
        logger.info("Application startup complete")
        yield
    
    logger.info("Application shutdown complete")

# Create FastAPI application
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

# Add middleware
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include production routes
app.include_router(general_router       , prefix="/general"         , tags=["general"])
app.include_router(protocol_router      , prefix="/protocol"        , tags=["protocol"])
app.include_router(manage_router        , prefix="/manage"          , tags=["manage"])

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
        timeout_keep_alive=30,
        limit_concurrency=150,
        backlog=200
    )