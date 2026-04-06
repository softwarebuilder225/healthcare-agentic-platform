"""
Cached Agent Service — Redis-backed cache for agent and tool configurations.

Cache keys:
  agent:{agent_type}            → CachedAgentConfig (orchestrator)
  tool:{tool_name}              → CachedToolConfig  (specialist/function)
  agent_tools:{agent_type}      → list[CachedToolConfig] (all tools for an orchestrator)
  agent_sub_agents:{agent_type} → list[CachedSubAgentConfig] (all sub-agent delegations)

TTL: 24 hours. Redis → DB fallback on cache miss.
All servers share the same Redis cache. Graceful degradation if Redis unavailable.
"""
import logging
import json
from typing import Dict, Optional, Any, List
from dataclasses import dataclass, asdict, field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.sqlalchemy_models.my_trials._agent.agent import (
    AgentMaster, AgentMasterTool, AgentAvailableTools, AgentModelList,
)
from _agents._agent_config import AgentConfigManager, AgentRuntimeConfig, ToolRuntimeConfig, SubAgentRuntimeConfig

logger = logging.getLogger(__name__)

REDIS_CACHE_TTL = 86400  # 24 hours


@dataclass
class CachedAgentConfig:
    """Cached orchestrator config stored in Redis"""
    agent_type: str
    model_id: str
    model_name: str
    model_path: str
    system_prompt: str
    temperature: float
    max_tokens: int
    max_output_tokens: Optional[int] = None
    thinking_budget_tokens: Optional[int] = None
    supports_tools: bool = True
    supports_streaming: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CachedAgentConfig":
        return cls(**data)

    @classmethod
    def from_runtime(cls, cfg: AgentRuntimeConfig) -> "CachedAgentConfig":
        return cls(
            agent_type=cfg.agent_type,
            model_id=cfg.model_id,
            model_name=cfg.model_name,
            model_path=cfg.model_path,
            system_prompt=cfg.system_prompt,
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
            max_output_tokens=cfg.max_output_tokens,
            thinking_budget_tokens=None,
            supports_tools=cfg.supports_tools,
            supports_streaming=cfg.supports_streaming,
        )


@dataclass
class CachedToolConfig:
    """Cached tool config stored in Redis"""
    tool_name: str
    tool_category: str
    tool_scope: str
    model_id: Optional[str]
    model_name: Optional[str]
    model_path: Optional[str]
    system_prompt: Optional[str]
    temperature: float = 0.0
    max_output_tokens: Optional[int] = None
    supports_tools: bool = True
    supports_streaming: bool = True
    tool_config: Dict[str, Any] = field(default_factory=dict)
    display_name: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CachedToolConfig":
        return cls(**data)

    @classmethod
    def from_runtime(cls, cfg: ToolRuntimeConfig) -> "CachedToolConfig":
        return cls(
            tool_name=cfg.tool_name,
            tool_category=cfg.tool_category,
            tool_scope=cfg.tool_scope,
            model_id=cfg.model_id,
            model_name=cfg.model_name,
            model_path=cfg.model_path,
            system_prompt=cfg.system_prompt,
            temperature=cfg.temperature,
            max_output_tokens=cfg.max_output_tokens,
            supports_tools=cfg.supports_tools,
            supports_streaming=cfg.supports_streaming,
            tool_config=cfg.tool_config,
            display_name=cfg.display_name,
        )


@dataclass
class CachedSubAgentConfig:
    """Cached sub-agent delegation config stored in Redis"""
    agent_type: str
    model_id: str
    model_name: str
    model_path: str
    system_prompt: str
    description: Optional[str] = None
    display_name: Optional[str] = None
    temperature: float = 0.0
    max_tokens: int = 100000
    max_output_tokens: Optional[int] = None
    thinking_budget_tokens: Optional[int] = None
    supports_tools: bool = True
    supports_streaming: bool = True
    delegation_config: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CachedSubAgentConfig":
        return cls(**data)

    @classmethod
    def from_runtime(cls, cfg: SubAgentRuntimeConfig) -> "CachedSubAgentConfig":
        return cls(
            agent_type=cfg.agent_type,
            model_id=cfg.model_id,
            model_name=cfg.model_name,
            model_path=cfg.model_path,
            system_prompt=cfg.system_prompt,
            description=cfg.description,
            display_name=cfg.display_name,
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
            max_output_tokens=cfg.max_output_tokens,
            thinking_budget_tokens=cfg.thinking_budget_tokens,
            supports_tools=cfg.supports_tools,
            supports_streaming=cfg.supports_streaming,
            delegation_config=cfg.delegation_config,
        )


class CachedAgentService:
    """
    Singleton service for cached agent + tool configurations.

    Redis key patterns:
      agent:{agent_type}         → CachedAgentConfig JSON
      tool:{tool_name}           → CachedToolConfig JSON
      agent_tools:{agent_type}   → JSON array of CachedToolConfig
    """

    _instance: Optional["CachedAgentService"] = None
    _initialized: bool = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not self._initialized:
            self.redis_client = None
            self._initialized = True
            logger.info("CachedAgentService initialized")

    # ------------------------------------------------------------------
    # Redis helpers
    # ------------------------------------------------------------------

    async def _get_redis(self):
        if self.redis_client is None:
            try:
                from common.cache.redis_config import get_redis_client
                self.redis_client = await get_redis_client()
                await self.redis_client.ping()
                logger.info("Redis connected for agent caching")
            except Exception as e:
                logger.warning(f"Redis unavailable for agent caching: {e}")
                self.redis_client = False
        return self.redis_client if self.redis_client is not False else None

    async def _redis_get(self, key: str) -> Optional[str]:
        try:
            redis = await self._get_redis()
            if redis:
                return await redis.get(key)
        except Exception as e:
            logger.warning(f"Redis GET failed for '{key}': {e}")
        return None

    async def _redis_set(self, key: str, value: str) -> None:
        try:
            redis = await self._get_redis()
            if redis:
                await redis.setex(key, REDIS_CACHE_TTL, value)
        except Exception as e:
            logger.warning(f"Redis SET failed for '{key}': {e}")

    async def _redis_delete(self, *keys: str) -> None:
        try:
            redis = await self._get_redis()
            if redis and keys:
                await redis.delete(*keys)
        except Exception as e:
            logger.warning(f"Redis DELETE failed: {e}")

    # ------------------------------------------------------------------
    # Orchestrator agent config
    # ------------------------------------------------------------------

    async def get_agent_config(
        self, agent_type: str, db_session: AsyncSession
    ) -> CachedAgentConfig:
        """
        Get agent config from Redis → DB fallback.
        """
        key = f"agent:{agent_type}"
        raw = await self._redis_get(key)
        if raw:
            logger.debug(f"Agent config cache HIT (Redis): {agent_type}")
            return CachedAgentConfig.from_dict(json.loads(raw))

        logger.warning(f"Agent config cache MISS: {agent_type} — loading from DB")
        cfg = await self._load_agent_from_db(agent_type, db_session)
        await self._redis_set(key, json.dumps(cfg.to_dict()))
        return cfg

    async def _load_agent_from_db(
        self, agent_type: str, db_session: AsyncSession
    ) -> CachedAgentConfig:
        stmt = (
            select(AgentMaster, AgentModelList)
            .join(AgentModelList, AgentMaster.default_model_id == AgentModelList.model_id)
            .where(AgentMaster.agent_id == agent_type)
        )
        result = await db_session.execute(stmt)
        row = result.first()
        if not row:
            raise ValueError(f"No active agent configuration found for type: {agent_type}")
        master, model = row
        return CachedAgentConfig(
            agent_type=agent_type,
            model_id=model.model_id,
            model_name=model.model_name,
            model_path=model.model_path,
            system_prompt=master.default_system_prompt,
            temperature=master.default_temperature,
            max_tokens=master.default_max_tokens,
            max_output_tokens=model.max_output_tokens,
            thinking_budget_tokens=model.config.get("thinking_budget_tokens") if model.config else None,
            supports_tools=model.supports_tools,
            supports_streaming=model.supports_streaming,
        )

    # ------------------------------------------------------------------
    # Tool config
    # ------------------------------------------------------------------

    async def get_tool_config(
        self, tool_name: str, db_session: AsyncSession
    ) -> CachedToolConfig:
        """Get a single tool config from Redis → DB fallback"""
        key = f"tool:{tool_name}"
        raw = await self._redis_get(key)
        if raw:
            logger.debug(f"Tool config cache HIT (Redis): {tool_name}")
            return CachedToolConfig.from_dict(json.loads(raw))

        logger.warning(f"Tool config cache MISS: {tool_name} — loading from DB")
        mgr = AgentConfigManager(db_session)
        runtime = await mgr.get_tool_config(tool_name)
        cfg = CachedToolConfig.from_runtime(runtime)
        await self._redis_set(key, json.dumps(cfg.to_dict()))
        return cfg

    async def get_agent_tools(
        self, agent_type: str, db_session: AsyncSession
    ) -> List[CachedToolConfig]:
        """Get all tools available to an orchestrator from Redis -> DB fallback"""
        key = f"agent_tools:{agent_type}"
        raw = await self._redis_get(key)
        if raw:
            logger.debug(f"Agent tools cache HIT (Redis): {agent_type}")
            return [CachedToolConfig.from_dict(t) for t in json.loads(raw)]

        logger.warning(f"Agent tools cache MISS: {agent_type} — loading from DB")
        mgr = AgentConfigManager(db_session)
        runtime_tools = await mgr.get_agent_tools(agent_type)
        cached_tools = [CachedToolConfig.from_runtime(t) for t in runtime_tools]
        await self._redis_set(key, json.dumps([t.to_dict() for t in cached_tools]))
        return cached_tools

    # ------------------------------------------------------------------
    # Sub-agent delegation config
    # ------------------------------------------------------------------

    async def get_agent_sub_agents(
        self, agent_type: str, db_session: AsyncSession
    ) -> List[CachedSubAgentConfig]:
        """Get all sub-agent delegations for an orchestrator from Redis -> DB fallback"""
        key = f"agent_sub_agents:{agent_type}"
        raw = await self._redis_get(key)
        if raw:
            logger.debug(f"Agent sub-agents cache HIT (Redis): {agent_type}")
            return [CachedSubAgentConfig.from_dict(sa) for sa in json.loads(raw)]

        logger.warning(f"Agent sub-agents cache MISS: {agent_type} — loading from DB")
        mgr = AgentConfigManager(db_session)
        runtime_sub_agents = await mgr.get_agent_sub_agents(agent_type)
        cached = [CachedSubAgentConfig.from_runtime(sa) for sa in runtime_sub_agents]
        await self._redis_set(key, json.dumps([sa.to_dict() for sa in cached]))
        return cached

    # ------------------------------------------------------------------
    # Cache management
    # ------------------------------------------------------------------

    async def invalidate(
        self,
        agent_type: Optional[str] = None,
        tool_name: Optional[str] = None,
    ) -> None:
        """Invalidate specific cache keys. Pass None to skip that scope."""
        keys_to_delete = []
        if agent_type:
            keys_to_delete.extend([f"agent:{agent_type}", f"agent_tools:{agent_type}", f"agent_sub_agents:{agent_type}"])
        if tool_name:
            keys_to_delete.append(f"tool:{tool_name}")
        if keys_to_delete:
            await self._redis_delete(*keys_to_delete)
            logger.info(f"Invalidated cache keys: {keys_to_delete}")

    async def initialize_cache(self, db_session: AsyncSession) -> None:
        """
        Warm Redis with all active agent + tool configs on startup.
        Called once from the FastAPI lifespan handler.
        """
        # Load all agents
        agent_stmt = (
            select(AgentMaster, AgentModelList)
            .join(AgentModelList, AgentMaster.default_model_id == AgentModelList.model_id)
        )
        agent_rows = (await db_session.execute(agent_stmt)).all()
        for master, model in agent_rows:
            cfg = CachedAgentConfig(
                agent_type=master.agent_id,
                model_id=model.model_id,
                model_name=model.model_name,
                model_path=model.model_path,
                system_prompt=master.default_system_prompt,
                temperature=master.default_temperature,
                max_tokens=master.default_max_tokens,
                max_output_tokens=model.max_output_tokens,
                thinking_budget_tokens=model.config.get("thinking_budget_tokens") if model.config else None,
                supports_tools=model.supports_tools,
                supports_streaming=model.supports_streaming,
            )
            await self._redis_set(f"agent:{master.agent_id}", json.dumps(cfg.to_dict()))

        # Load all tools
        tool_stmt = (
            select(AgentMasterTool, AgentModelList)
            .outerjoin(AgentModelList, AgentMasterTool.model_id == AgentModelList.model_id)
        )
        tool_rows = (await db_session.execute(tool_stmt)).all()
        for tool, model in tool_rows:
            cfg = CachedToolConfig(
                tool_name=tool.tool_id,
                tool_category=tool.tool_category,
                tool_scope=tool.tool_scope,
                model_id=model.model_id if model else None,
                model_name=model.model_name if model else None,
                model_path=model.model_path if model else None,
                system_prompt=tool.system_prompt,
                temperature=tool.temperature if tool.temperature is not None else 0.0,
                max_output_tokens=model.max_output_tokens if model else None,
                supports_tools=model.supports_tools if model else True,
                supports_streaming=model.supports_streaming if model else True,
                tool_config=tool.tool_config or {},
                display_name=tool.display_name,
            )
            await self._redis_set(f"tool:{tool.tool_id}", json.dumps(cfg.to_dict()))

        # Load agent→tool lists (only target_type='tool' rows)
        tools_by_agent: Dict[str, List[CachedToolConfig]] = {}
        avail_stmt = (
            select(AgentAvailableTools, AgentMasterTool, AgentModelList)
            .join(AgentMasterTool, AgentAvailableTools.tool_id == AgentMasterTool.tool_id)
            .outerjoin(AgentModelList, AgentMasterTool.model_id == AgentModelList.model_id)
            .where(AgentAvailableTools.target_type == 'tool')
            .order_by(AgentAvailableTools.agent_id, AgentAvailableTools.sequence_order)
        )
        for avail, tool, model in (await db_session.execute(avail_stmt)).all():
            cfg = CachedToolConfig(
                tool_name=tool.tool_id,
                tool_category=tool.tool_category,
                tool_scope=tool.tool_scope,
                model_id=model.model_id if model else None,
                model_name=model.model_name if model else None,
                model_path=model.model_path if model else None,
                system_prompt=tool.system_prompt,
                temperature=tool.temperature if tool.temperature is not None else 0.0,
                max_output_tokens=model.max_output_tokens if model else None,
                supports_tools=model.supports_tools if model else True,
                supports_streaming=model.supports_streaming if model else True,
                tool_config=tool.tool_config or {},
                display_name=tool.display_name,
            )
            tools_by_agent.setdefault(avail.agent_id, []).append(cfg)

        for agent_type, tools in tools_by_agent.items():
            await self._redis_set(
                f"agent_tools:{agent_type}",
                json.dumps([t.to_dict() for t in tools]),
            )

        # Load agent→agent delegation lists (only target_type='agent' rows)
        sub_agents_by_agent: Dict[str, List[CachedSubAgentConfig]] = {}
        sa_stmt = (
            select(AgentAvailableTools, AgentMaster, AgentModelList)
            .join(AgentMaster, AgentAvailableTools.target_agent_id == AgentMaster.agent_id)
            .outerjoin(AgentModelList, AgentMaster.default_model_id == AgentModelList.model_id)
            .where(AgentAvailableTools.target_type == 'agent')
            .order_by(AgentAvailableTools.agent_id, AgentAvailableTools.sequence_order)
        )
        for avail, master, model in (await db_session.execute(sa_stmt)).all():
            if model is None:
                continue
            cfg = CachedSubAgentConfig(
                agent_type=master.agent_id,
                model_id=model.model_id,
                model_name=model.model_name,
                model_path=model.model_path,
                system_prompt=master.default_system_prompt,
                description=master.agent_description,
                display_name=master.agent_name,
                temperature=master.default_temperature or 0.0,
                max_tokens=master.default_max_tokens or 100000,
                max_output_tokens=model.max_output_tokens,
                thinking_budget_tokens=model.config.get("thinking_budget_tokens") if model.config else None,
                supports_tools=model.supports_tools,
                supports_streaming=model.supports_streaming,
                delegation_config=avail.delegation_config or {},
            )
            sub_agents_by_agent.setdefault(avail.agent_id, []).append(cfg)

        for agent_type, sub_agents in sub_agents_by_agent.items():
            await self._redis_set(
                f"agent_sub_agents:{agent_type}",
                json.dumps([sa.to_dict() for sa in sub_agents]),
            )

        logger.info(
            f"Agent cache initialized: {len(agent_rows)} agents, "
            f"{len(tool_rows)} tools, {len(tools_by_agent)} agent-tool lists, "
            f"{len(sub_agents_by_agent)} agent-delegation lists"
        )


# Singleton instance
cached_agent_service = CachedAgentService()


async def initialize_agent_cache(db_session: AsyncSession) -> None:
    """
    Call from FastAPI lifespan to warm the Redis cache on startup.

    Example::

        @asynccontextmanager
        async def lifespan(app: FastAPI):
            async with get_db_session() as db:
                await initialize_agent_cache(db)
            yield
    """
    await cached_agent_service.initialize_cache(db_session)
    logger.info("Agent cache initialization complete")
