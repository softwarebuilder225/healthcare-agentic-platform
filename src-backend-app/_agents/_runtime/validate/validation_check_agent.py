"""
Validation Check Agent.

Generic specialist agent that performs a single validation check (structural
completeness, content quality, regulatory alignment, internal consistency,
or cross-document consistency).

The check type and behaviour are determined by the system prompt loaded from
the database — a single ``ValidationCheckAgent`` class handles all check types.

Mirrors ``generate_doc_agent.py`` in the generate pipeline.

Public API
----------
ValidationCheckAgentDeps    — pydantic-ai dependency model
ValidationCheckAgent        — the agent class
make_validation_check_deps  — factory that resolves DB config and builds deps
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict
from pydantic_ai import Agent, RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from _agents._agent_config import AgentConfigManager, AgentRuntimeConfig
from common.utils.util_ml import get_bedrock_model_config, build_model_settings
from common.utils.utils_websocket import websocket_manager, Message
from my_trials.validate.validation_models import ValidationCheckResult

logger = logging.getLogger(__name__)


# ============================================================================
# Dependencies
# ============================================================================

class ValidationCheckAgentDeps(BaseModel):
    """Injected dependencies for every ValidationCheckAgent run."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    db_session: AsyncSession
    deliverable_id: int
    trial_id: int
    org_id: int
    user_id: int

    # Observability
    job_id: int
    step_id: int

    kb_service: Any  # KnowledgeBaseService
    connection_id: str

    config: AgentRuntimeConfig
    event_writer: Any = None  # Optional PipelineEventWriter

    # Document content retrieved from DataHub, passed in the prompt
    document_content: str = ""


# ============================================================================
# Agent
# ============================================================================

class ValidationCheckAgent:
    """
    Generic validation check agent.

    The agent type (and therefore the DB-configured system prompt, model,
    and temperature) is determined at construction time from the
    ``agent_type`` string that matches ``AgentMasterTool.tool_id`` in the DB.

    Usage::

        agent = ValidationCheckAgent(agent_type="validate_structural_completeness")
        result, thinking_steps = await agent.run(deps, prompt)
    """

    output_type = ValidationCheckResult

    def __init__(self, agent_type: str) -> None:
        self.agent_type = agent_type
        self._agent: Optional[Agent] = None

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(
        self,
        deps: ValidationCheckAgentDeps,
        prompt: str,
    ) -> tuple[ValidationCheckResult, List[Dict[str, Any]]]:
        """
        Run the agent, return ``(output, thinking_steps)``.

        ``thinking_steps`` is a list of ``{timestamp, type, content, tokens}``
        dicts ready for JSONB storage in ``agent_job_steps.thinking_steps``.
        """
        agent = await self._get_or_create_agent(deps)
        result = await agent.run(
            prompt,
            deps=deps,
            model_settings=self._model_settings(deps),
        )
        thinking_steps = self._extract_thinking(result)
        return result.output, thinking_steps

    # ------------------------------------------------------------------
    # Agent construction (cached per instance)
    # ------------------------------------------------------------------

    async def _get_or_create_agent(self, deps: ValidationCheckAgentDeps) -> Agent:
        if self._agent is None:
            self._agent = self._build_agent(deps)
            self._register_tools()
        return self._agent

    def _build_agent(self, deps: ValidationCheckAgentDeps) -> Agent:
        is_bedrock, bedrock_model = get_bedrock_model_config(deps.config.model_path)
        model = bedrock_model if is_bedrock else deps.config.model_path
        return Agent(
            model=model,
            system_prompt=deps.config.system_prompt,
            deps_type=ValidationCheckAgentDeps,
            output_type=self.output_type,
            retries=2,
        )

    def _model_settings(self, deps: ValidationCheckAgentDeps) -> Dict[str, Any]:
        return build_model_settings(
            model_path=deps.config.model_path,
            max_output_tokens=deps.config.max_output_tokens,
            temperature=deps.config.temperature,
            thinking_budget_tokens=deps.config.thinking_budget_tokens,
            has_structured_output=True,
        )

    # ------------------------------------------------------------------
    # Tool registration
    # ------------------------------------------------------------------

    def _register_tools(self) -> None:

        @self._agent.tool(retries=2)
        async def search_knowledge_base(
            ctx: RunContext[ValidationCheckAgentDeps],
            query: str,
            max_results: int = 4,
        ) -> List[Dict[str, Any]]:
            """Search the knowledge base for relevant regulatory guidance,
            trial precedents, or domain best-practices to support validation findings.

            Returns a list of documents each with 'title', 'summary',
            'similarity_score', and 'source_type'.
            """
            try:
                results = await ctx.deps.kb_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                await _broadcast(
                    ctx.deps,
                    "validation_tool_call",
                    action="my_trials_deliverables_validate",
                    tool_name="search_knowledge_base",
                    input_summary=query[:200],
                    output_summary=f"{len(results)} result(s) returned",
                )
                return results or []
            except Exception as exc:
                logger.error("KB search failed in validation check: %s", exc, exc_info=True)
                return []

    # ------------------------------------------------------------------
    # Thinking extraction
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_thinking(result) -> List[Dict[str, Any]]:
        steps: List[Dict[str, Any]] = []
        try:
            for msg in result.all_messages():
                for part in getattr(msg, "parts", []):
                    part_type = type(part).__name__.lower()
                    if "thinking" not in part_type:
                        continue
                    content = getattr(part, "thinking", None) or getattr(part, "content", "")
                    tokens = getattr(part, "input_tokens", None) or 0
                    steps.append({
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "type": "thinking",
                        "content": content,
                        "tokens": tokens,
                    })
        except Exception as exc:
            logger.warning("Could not extract thinking steps: %s", exc)
        return steps


# ============================================================================
# Internal helper
# ============================================================================

async def _broadcast(deps: ValidationCheckAgentDeps, msg_type: str, **kwargs) -> None:
    """Fire-and-forget: dual-write via event_writer (Redis + WS) when available,
    else fall back to WS-only broadcast."""
    try:
        if deps.event_writer:
            extra = {k: v for k, v in kwargs.items() if k not in ("action", "job_id")}
            await deps.event_writer.emit(event_type=msg_type, **extra)
        else:
            await websocket_manager.send_to_user(
                org_id=deps.org_id,
                user_id=deps.user_id,
                message=Message(type=msg_type, job_id=deps.job_id, **kwargs).to_dict(),
            )
    except Exception as exc:
        logger.debug("Broadcast failed (%s): %s", msg_type, exc)


# ============================================================================
# Deps factory
# ============================================================================

async def make_validation_check_deps(
    *,
    db_session: AsyncSession,
    deliverable_id: int,
    trial_id: int,
    org_id: int,
    user_id: int,
    job_id: int,
    step_id: int,
    kb_service,
    connection_id: str,
    agent_type: str,
    document_content: str = "",
    event_writer=None,
) -> ValidationCheckAgentDeps:
    """
    Resolve agent config from DB and build deps.

    Uses ``AgentConfigManager.get_tool_config`` to load the system prompt,
    model, and temperature for the given ``agent_type`` (tool_id).

    Raises ``AgentConfigurationError`` if no config is found.
    """
    config_manager = AgentConfigManager(db_session)
    tool_cfg = await config_manager.get_tool_config(agent_type)
    config = AgentRuntimeConfig(
        agent_type=agent_type,
        model_id=tool_cfg.model_id or "",
        model_name=tool_cfg.model_name or "",
        model_path=tool_cfg.model_path or "",
        system_prompt=tool_cfg.system_prompt or "",
        temperature=tool_cfg.temperature,
        max_tokens=100_000,
        max_output_tokens=tool_cfg.max_output_tokens,
        thinking_budget_tokens=None,
        supports_tools=tool_cfg.supports_tools,
        supports_streaming=tool_cfg.supports_streaming,
    )
    return ValidationCheckAgentDeps(
        db_session=db_session,
        deliverable_id=deliverable_id,
        trial_id=trial_id,
        org_id=org_id,
        user_id=user_id,
        job_id=job_id,
        step_id=step_id,
        kb_service=kb_service,
        connection_id=connection_id,
        config=config,
        document_content=document_content,
        event_writer=event_writer,
    )
