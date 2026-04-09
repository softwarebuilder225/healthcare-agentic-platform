"""
Validation Planner Agent.

Analyses document content + user intent and returns a ``ValidationPlan``
that the pipeline handler uses to drive the parallel specialist check agents.

If the plan contains ``questions_for_user``, the handler pauses the job
(status = awaiting_user) and sends the questions to the WebSocket client.

Mirrors ``generation_planner.py`` in the generate pipeline.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict
from pydantic_ai import Agent, RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from _agents._agent_config import AgentConfigManager, AgentRuntimeConfig
from common.utils.util_ml import get_bedrock_model_config, build_model_settings
from common.utils.utils_websocket import websocket_manager, Message
from my_trials.validate.validation_models import ValidationPlan

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VALIDATION_PLANNER_AGENT_TYPE = "validator_planner"


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

class ValidationPlannerDeps(BaseModel):
    """Injected dependencies for the validation planner agent."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    db_session: AsyncSession
    deliverable_id: int
    trial_id: int
    org_id: int
    user_id: int
    job_id: int
    step_id: int
    kb_service: Any  # KnowledgeBaseService
    connection_id: str
    config: AgentRuntimeConfig
    event_writer: Any = None  # Optional PipelineEventWriter — when set, broadcasts go to Redis + WS


# ---------------------------------------------------------------------------
# Agent class
# ---------------------------------------------------------------------------

class ValidatorPlannerAgent:
    """
    Wraps the pydantic-ai planning agent for validation.

    Usage::

        planner = ValidatorPlannerAgent()
        plan, thinking_steps = await planner.run(deps, prompt)
    """

    def __init__(self) -> None:
        self._agent: Optional[Agent] = None

    async def run(
        self, deps: ValidationPlannerDeps, prompt: str
    ) -> tuple[ValidationPlan, list[dict]]:
        agent = await self._get_or_create_agent(deps)

        await _broadcast(
            deps, "validation_job_status",
            action="my_trials_deliverables_validate",
            status="planning",
            stage="validation_planning",
            progress_pct=5,
        )

        result = await agent.run(
            prompt,
            deps=deps,
            model_settings=self._model_settings(deps),
        )

        thinking_steps = _extract_thinking(result)

        await _broadcast(
            deps, "validation_job_status",
            action="my_trials_deliverables_validate",
            status="planning_complete",
            stage="validation_planning",
            progress_pct=15,
        )
        return result.output, thinking_steps

    # ------------------------------------------------------------------

    async def _get_or_create_agent(self, deps: ValidationPlannerDeps) -> Agent:
        if self._agent is None:
            self._agent = self._build_agent(deps)
            self._register_tools()
        return self._agent

    def _build_agent(self, deps: ValidationPlannerDeps) -> Agent:
        is_bedrock, bedrock_model = get_bedrock_model_config(deps.config.model_path)
        model = bedrock_model if is_bedrock else deps.config.model_path
        return Agent(
            model=model,
            system_prompt=deps.config.system_prompt,
            deps_type=ValidationPlannerDeps,
            output_type=ValidationPlan,
            retries=2,
        )

    def _model_settings(self, deps: ValidationPlannerDeps) -> Dict[str, Any]:
        return build_model_settings(
            model_path=deps.config.model_path,
            max_output_tokens=deps.config.max_output_tokens,
            temperature=deps.config.temperature,
            thinking_budget_tokens=deps.config.thinking_budget_tokens,
            has_structured_output=True,
        )

    def _register_tools(self) -> None:

        @self._agent.tool(retries=2)
        async def search_knowledge_base(
            ctx: RunContext[ValidationPlannerDeps],
            query: str,
            max_results: int = 5,
        ) -> List[Dict[str, Any]]:
            """Search knowledge base for trial precedents and regulatory guidance
            that should inform validation planning decisions."""
            try:
                results = await ctx.deps.kb_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                return results or []
            except Exception as exc:
                logger.error("KB search in validation planner failed: %s", exc, exc_info=True)
                return []


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

async def make_validation_planner_deps(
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
    event_writer=None,
) -> ValidationPlannerDeps:
    """Resolve planner tool config from DB and return ``ValidationPlannerDeps``."""
    config_manager = AgentConfigManager(db_session)
    tool_cfg = await config_manager.get_tool_config(VALIDATION_PLANNER_AGENT_TYPE)
    config = AgentRuntimeConfig(
        agent_type=VALIDATION_PLANNER_AGENT_TYPE,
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
    return ValidationPlannerDeps(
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
        event_writer=event_writer,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_thinking(result) -> List[Dict[str, Any]]:
    """Extract thinking steps from pydantic-ai result for JSONB storage."""
    from datetime import datetime, timezone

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


async def _broadcast(deps: ValidationPlannerDeps, msg_type: str, **kwargs) -> None:
    """Fire-and-forget: dual-write via event_writer (Redis + WS) when available,
    else fall back to WS-only broadcast."""
    try:
        if deps.event_writer:
            # Drop keys the event_writer already owns (action, job_id)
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
