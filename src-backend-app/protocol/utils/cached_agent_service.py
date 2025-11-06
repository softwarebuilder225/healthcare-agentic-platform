"""
Cached Agent Service - Simple Redis-based caching for agent configurations

This service caches BOTH default and section-specific agent configurations in Redis with 24-hour TTL.
Zero database queries for agent config in normal operation.

Caching Strategy:
- Redis (24-hour TTL) → Database (fallback only on cache miss)
- All servers share the same Redis cache
- Graceful degradation if Redis unavailable

What's Cached:
1. Default agent configs (agent_config:{agent_type})
2. Section-specific configs (section_config:{protocol_id}:{section_id}:{agent_type})
3. "No override" markers (to prevent repeated DB queries for sections without custom configs)

Key Benefits:
- Zero database queries for agent config in normal operation (both default and section-specific)
- Shared cache across multiple server instances
- Auto-refresh every 24 hours via Redis TTL
- Simple and maintainable
- Handles edge case: caching "no override exists" prevents wasted DB queries
"""
import logging
import json
from typing import Dict, Optional, Any
from dataclasses import dataclass, asdict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic_ai import Agent

from common.sqlalchemy_models.protocol.agent import AgentMaster, AgentModelList
from common.sqlalchemy_models.protocol.sections import SectionAgentRelation
from protocol._agents._main import SectionAgentFactory

logger = logging.getLogger(__name__)

# Redis cache TTL (24 hours - agent configs rarely change)
REDIS_CACHE_TTL = 86400


@dataclass
class CachedAgentConfig:
    """Cached agent configuration stored in Redis"""
    agent_type: str
    model_id: int
    model_name: str
    model_path: str
    system_prompt: str
    temperature: float
    max_tokens: int
    # The provider's output token hard limit for responses (used to set model_settings.max_tokens)
    # Optional to remain backward-compatible with existing Redis cache entries
    max_output_tokens: Optional[int] = None
    supports_tools: bool = True
    supports_streaming: bool = True
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for Redis storage"""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'CachedAgentConfig':
        """Create from dictionary (Redis retrieval)"""
        return cls(**data)


class CachedAgentService:
    """
    Singleton service for cached agent configurations with Redis
    
    Caches in Redis (with 24-hour TTL):
    - Default agent system prompts and model configs
    - Section-specific overrides (custom prompts, temperatures, models)
    - "No override exists" markers (prevents wasted DB queries)
    
    Does NOT cache (user-specific or dynamic):
    - Conversations (stored in DB)
    - Messages (stored in DB)
    - User preferences (stored in DB)
    
    Redis Key Patterns:
    - agent_config:{agent_type} → Default config for an agent type
    - section_config:{protocol_id}:{section_id}:{agent_type} → Section-specific config OR "no override" marker
    """
    
    _instance: Optional['CachedAgentService'] = None
    _initialized: bool = False
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if not self._initialized:
            self.agent_instances: Dict[str, Any] = {}  # Cached agent class instances
            self.redis_client = None
            self._initialized = True
            logger.info("CachedAgentService initialized")
    
    async def _get_redis_client(self):
        """Get Redis client if available"""
        if self.redis_client is None:
            try:
                from common.cache.redis_config import get_redis_client
                self.redis_client = await get_redis_client()
                await self.redis_client.ping()
                logger.info("Redis connected for agent caching")
            except Exception as e:
                logger.warning(f"Redis not available for agent caching: {e}")
                self.redis_client = False  # Mark as unavailable
        return self.redis_client if self.redis_client is not False else None
    
    async def _save_to_redis(self, agent_type: str, config: CachedAgentConfig):
        """Save config to Redis with 24-hour TTL"""
        try:
            redis = await self._get_redis_client()
            if redis:
                key = f"agent_config:{agent_type}"
                await redis.setex(key, REDIS_CACHE_TTL, json.dumps(config.to_dict()))
                logger.debug(f"Saved {agent_type} config to Redis (TTL: {REDIS_CACHE_TTL}s)")
        except Exception as e:
            logger.warning(f"Failed to save agent config to Redis: {e}")
    
    async def _save_section_config_to_redis(
        self, 
        protocol_id: int, 
        section_id: int, 
        agent_type: str, 
        config: Optional[CachedAgentConfig]
    ):
        """
        Save section-specific config to Redis with 24-hour TTL
        
        If config is None, we cache that this section has NO overrides.
        This prevents repeated DB queries for sections without custom configs.
        """
        try:
            redis = await self._get_redis_client()
            if redis:
                key = f"section_config:{protocol_id}:{section_id}:{agent_type}"
                if config:
                    await redis.setex(key, REDIS_CACHE_TTL, json.dumps(config.to_dict()))
                    logger.debug(f"Saved section-specific config to Redis: {key}")
                else:
                    # Cache "no override exists" - use special marker
                    await redis.setex(key, REDIS_CACHE_TTL, json.dumps({"no_override": True}))
                    logger.debug(f"Saved 'no override' marker to Redis: {key}")
        except Exception as e:
            logger.warning(f"Failed to save section config to Redis: {e}")
    
    async def _load_from_redis(self, agent_type: str) -> Optional[CachedAgentConfig]:
        """Load config from Redis if available"""
        try:
            redis = await self._get_redis_client()
            if redis:
                key = f"agent_config:{agent_type}"
                data = await redis.get(key)
                if data:
                    logger.debug(f"Loaded {agent_type} config from Redis")
                    cfg = CachedAgentConfig.from_dict(json.loads(data))
                    # Backward compatibility: older cached entries may lack max_output_tokens.
                    # Treat those as stale so we reload from DB with accurate model caps.
                    if cfg.max_output_tokens is None:
                        logger.info(
                            f"Stale cache entry for {agent_type} (missing max_output_tokens) - forcing DB reload"
                        )
                        return None
                    return cfg
        except Exception as e:
            logger.warning(f"Failed to load agent config from Redis: {e}")
        return None
    
    async def _load_section_config_from_redis(
        self, 
        protocol_id: int, 
        section_id: int, 
        agent_type: str
    ) -> Optional[CachedAgentConfig]:
        """
        Load section-specific config from Redis if available
        
        Returns:
            - CachedAgentConfig if section has custom config
            - None if cache miss (need to check DB)
            - False if we cached "no override exists" (skip DB query)
        """
        try:
            redis = await self._get_redis_client()
            if redis:
                key = f"section_config:{protocol_id}:{section_id}:{agent_type}"
                data = await redis.get(key)
                if data:
                    parsed = json.loads(data)
                    # Check if this is a "no override" marker
                    if parsed.get("no_override"):
                        logger.debug(f"Redis cache: section has NO override: {key}")
                        return False  # Cached "no override" - skip DB
                    logger.debug(f"Loaded section-specific config from Redis: {key}")
                    cfg = CachedAgentConfig.from_dict(parsed)
                    # If missing max_output_tokens, treat as stale so we rebuild from DB
                    if cfg.max_output_tokens is None:
                        logger.info(
                            f"Stale section config cache (missing max_output_tokens): {key} - forcing DB reload"
                        )
                        return None
                    return cfg
        except Exception as e:
            logger.warning(f"Failed to load section config from Redis: {e}")
        return None  # Cache miss - need to check DB
    
    async def _load_from_db(self, agent_type: str, db_session: AsyncSession) -> CachedAgentConfig:
        """Load config from database (fallback)"""
        stmt = (
            select(AgentMaster, AgentModelList)
            .join(AgentModelList, AgentMaster.default_model_id == AgentModelList.id)
            .where(
                AgentMaster.is_active == True,
                AgentMaster.agent_type == agent_type
            )
        )
        
        result = await db_session.execute(stmt)
        row = result.first()
        
        if not row:
            raise ValueError(f"No active agent configuration found for type: {agent_type}")
        
        agent_master, model = row
        
        config = CachedAgentConfig(
            agent_type=agent_type,
            model_id=model.id,
            model_name=model.model_name,
            model_path=model.model_path,
            system_prompt=agent_master.default_system_prompt,
            temperature=agent_master.default_temperature,
            max_tokens=agent_master.default_max_tokens,
            max_output_tokens=getattr(model, "max_output_tokens", None) or getattr(model, "max_tokens", None) or agent_master.default_max_tokens,
            supports_tools=model.supports_tools,
            supports_streaming=model.supports_streaming
        )
        
        logger.info(f"Loaded {agent_type} config from database")
        return config
    
    async def initialize_cache(self, db_session: AsyncSession):
        """
        Warm up Redis cache with all agent configurations
        
        Called once on application startup to populate Redis.
        """
        try:
            # Load all active agents from DB
            stmt = (
                select(AgentMaster, AgentModelList)
                .join(AgentModelList, AgentMaster.default_model_id == AgentModelList.id)
                .where(AgentMaster.is_active == True)
            )
            
            result = await db_session.execute(stmt)
            rows = result.all()
            
            # Save each to Redis
            for agent_master, model in rows:
                agent_type = agent_master.agent_type.value
                
                config = CachedAgentConfig(
                    agent_type=agent_type,
                    model_id=model.id,
                    model_name=model.model_name,
                    model_path=model.model_path,
                    system_prompt=agent_master.default_system_prompt,
                    temperature=agent_master.default_temperature,
                    max_tokens=agent_master.default_max_tokens,
                    max_output_tokens=getattr(model, "max_output_tokens", None) or getattr(model, "max_tokens", None) or agent_master.default_max_tokens,
                    supports_tools=model.supports_tools,
                    supports_streaming=model.supports_streaming
                )
                
                await self._save_to_redis(agent_type, config)
                logger.info(f"Initialized Redis cache for agent: {agent_type}")
            
            logger.info(f"✅ Agent cache initialized: {len(rows)} configs stored in Redis")
            
        except Exception as e:
            logger.error(f"Failed to initialize agent cache: {e}")
            raise
    
    async def get_agent_config(self, agent_type: str, db_session: AsyncSession) -> CachedAgentConfig:
        """
        Get agent configuration with Redis caching
        
        Flow: Redis (fast) → Database (fallback)
        
        Args:
            agent_type: Type of agent (e.g., 'objectives_endpoints')
            db_session: Database session (only used if Redis miss)
            
        Returns:
            CachedAgentConfig with all agent settings
        """
        # Try Redis first
        config = await self._load_from_redis(agent_type)
        if config:
            logger.debug(f"✅ Agent config cache HIT (Redis): {agent_type}")
            return config
        
        # Redis miss - load from DB
        logger.warning(f"⚠️ Agent config cache MISS (Redis): {agent_type} - loading from database")
        config = await self._load_from_db(agent_type, db_session)
        
        # Save to Redis for next time
        await self._save_to_redis(agent_type, config)
        
        return config
    
    def get_or_create_agent_instance(self, agent_type: str) -> Any:
        """
        Get or create agent class instance - reuse instances for efficiency
        
        Args:
            agent_type: Type of agent
            
        Returns:
            Agent class instance
        """
        if agent_type not in self.agent_instances:
            factory = SectionAgentFactory()
            agent_class = factory.get_agent_class(agent_type)
            if agent_class is None:
                raise ValueError(f"No agent class found for type: {agent_type}")
            
            # Create and cache the instance (in memory, very fast)
            self.agent_instances[agent_type] = agent_class
            logger.info(f"Created and cached agent instance for: {agent_type}")
        
        return self.agent_instances[agent_type]
    
    async def get_section_specific_config(
        self,
        db_session: AsyncSession,
        protocol_id: int,
        section_id: int,
        agent_type: str
    ) -> CachedAgentConfig:
        """
        Get section-specific configuration with Redis caching
        
        Flow:
        1. Check Redis for section-specific config
        2. If Redis has "no override" marker → use default config (cached)
        3. If Redis miss → check DB, cache result (either custom config or "no override")
        
        This eliminates DB queries for section config in normal operation.
        
        Args:
            db_session: Database session (only used on cache miss)
            protocol_id: Protocol ID
            section_id: Section ID
            agent_type: Agent type
            
        Returns:
            Agent configuration (either section-specific or default)
        """
        # Try Redis first for section-specific config
        cached_config = await self._load_section_config_from_redis(protocol_id, section_id, agent_type)
        
        if cached_config is False:
            # We cached "no override exists" - use default config
            logger.debug(f"✅ Section config cache HIT (no override): {protocol_id}/{section_id}/{agent_type}")
            return await self.get_agent_config(agent_type, db_session)
        
        if cached_config:
            # We cached the section-specific config
            logger.debug(f"✅ Section config cache HIT (custom config): {protocol_id}/{section_id}/{agent_type}")
            return cached_config
        
        # Redis miss - query database
        logger.warning(f"⚠️ Section config cache MISS: {protocol_id}/{section_id}/{agent_type} - querying DB")
        
        stmt = (
            select(SectionAgentRelation, AgentMaster, AgentModelList)
            .join(AgentMaster, SectionAgentRelation.agent_master_id == AgentMaster.id)
            .outerjoin(AgentModelList, SectionAgentRelation.model_id == AgentModelList.id)
            .where(
                SectionAgentRelation.protocol_id == protocol_id,
                SectionAgentRelation.section_id == section_id,
                AgentMaster.agent_type == agent_type,
                SectionAgentRelation.is_primary == True
            )
        )
        
        result = await db_session.execute(stmt)
        row = result.first()
        
        # If no section-specific relation exists, cache "no override" and use default
        if not row:
            await self._save_section_config_to_redis(protocol_id, section_id, agent_type, None)
            return await self.get_agent_config(agent_type, db_session)
        
        relation, master, section_model = row
        
        # Check if section has actual custom settings
        has_custom_settings = (
            relation.system_prompt is not None or
            relation.temperature is not None or
            relation.model_id is not None
        )
        
        if not has_custom_settings:
            # Relation exists but no custom settings - cache "no override"
            await self._save_section_config_to_redis(protocol_id, section_id, agent_type, None)
            return await self.get_agent_config(agent_type, db_session)
        
        # Build section-specific config
        default_config = await self.get_agent_config(agent_type, db_session)
        
        # Use section model or fall back to default
        if section_model:
            model_id = section_model.id
            model_name = section_model.model_name
            model_path = section_model.model_path
            supports_tools = section_model.supports_tools
            supports_streaming = section_model.supports_streaming
            max_output_tokens = getattr(section_model, "max_output_tokens", None) or getattr(section_model, "max_tokens", None) or default_config.max_output_tokens or default_config.max_tokens
        else:
            model_id = default_config.model_id
            model_name = default_config.model_name
            model_path = default_config.model_path
            supports_tools = default_config.supports_tools
            supports_streaming = default_config.supports_streaming
            max_output_tokens = default_config.max_output_tokens or default_config.max_tokens
        
        custom_config = CachedAgentConfig(
            agent_type=agent_type,
            model_id=model_id,
            model_name=model_name,
            model_path=model_path,
            system_prompt=relation.system_prompt or default_config.system_prompt,
            temperature=relation.temperature if relation.temperature is not None else default_config.temperature,
            max_tokens=relation.max_tokens or default_config.max_tokens,
            max_output_tokens=max_output_tokens,
            supports_tools=supports_tools,
            supports_streaming=supports_streaming
        )
        
        # Cache the section-specific config
        await self._save_section_config_to_redis(protocol_id, section_id, agent_type, custom_config)
        
        return custom_config
    
    async def clear_redis_cache(self):
        """Clear all agent configs from Redis - useful for forcing refresh"""
        try:
            redis = await self._get_redis_client()
            if redis:
                # Clear both default configs and section-specific configs
                patterns = ["agent_config:*", "section_config:*"]
                deleted = 0
                for pattern in patterns:
                    async for key in redis.scan_iter(match=pattern):
                        await redis.delete(key)
                        deleted += 1
                logger.info(f"Cleared {deleted} agent/section configs from Redis")
                return deleted
        except Exception as e:
            logger.error(f"Failed to clear Redis cache: {e}")
            return 0
    
    def clear_memory_cache(self):
        """Clear in-memory agent instances - useful for testing"""
        self.agent_instances.clear()
        logger.info("Cleared in-memory agent instances")
    
    async def get_cache_stats(self) -> Dict[str, Any]:
        """Get cache statistics for monitoring"""
        redis_available = False
        redis_default_configs = 0
        redis_section_configs = 0
        
        try:
            redis = await self._get_redis_client()
            if redis:
                redis_available = True
                # Count default agent config keys
                async for _ in redis.scan_iter(match="agent_config:*"):
                    redis_default_configs += 1
                # Count section-specific config keys
                async for _ in redis.scan_iter(match="section_config:*"):
                    redis_section_configs += 1
        except:
            pass
        
        return {
            "memory_cache": {
                "cached_instances": len(self.agent_instances),
                "agent_types": list(self.agent_instances.keys())
            },
            "redis_cache": {
                "available": redis_available,
                "ttl_seconds": REDIS_CACHE_TTL,
                "default_configs": redis_default_configs,
                "section_configs": redis_section_configs,
                "total_keys": redis_default_configs + redis_section_configs
            }
        }


# Singleton instance
cached_agent_service = CachedAgentService()


async def initialize_agent_cache(db_session: AsyncSession):
    """
    Initialize Redis cache with agent configurations on application startup
    
    This loads all agent configs from DB and stores them in Redis with 24-hour TTL.
    After this, all requests will use Redis (no DB queries for agent config).
    
    Call this function in your FastAPI lifespan:
    
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with get_db_session() as db:
            await initialize_agent_cache(db)
        yield
    """
    service = cached_agent_service
    
    # Load all agent configs from DB and populate Redis
    await service.initialize_cache(db_session)
    
    logger.info("✅ Agent cache initialization complete")
