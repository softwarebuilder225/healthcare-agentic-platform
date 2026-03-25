"""
New-document Generation Planner Agent.

Analyses trial context + knowledge-base evidence and returns a ``GenerationPlan``
that the orchestrator uses to drive the 6 parallel section agents.

If the plan contains ``questions_for_user``, the orchestrator pauses the job
(status = paused_for_input) and sends the questions to the WebSocket client.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent, RunContext

from _agents._agent_config import AgentConfigManager, AgentRuntimeConfig
from _agents._common.generate.generate_doc_agent import (
    GenerateDocAgentDeps as BatchSectionAgentDeps,
    _broadcast,
)
from common.utils.util_ml import get_bedrock_model_config, build_model_settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Output model
# ---------------------------------------------------------------------------

SECTION_ACTIONS = Literal["generate_fresh", "copy_from_db", "skip", "flag_for_review"]


class SectionStrategy(BaseModel):
    """Planning agent's strategy for a single section."""
    model_config = ConfigDict(extra="forbid")

    section_type: str = Field(description="SectionType enum value, e.g. 'full_protocol_objectives_endpoints'")
    action: SECTION_ACTIONS = Field(
        description=(
            "generate_fresh — run the batch section agent; "
            "copy_from_db — use approved DB draft verbatim; "
            "skip — section not applicable; "
            "flag_for_review — insufficient data, mark all fields uncertain"
        )
    )
    rationale: str = Field(description="Why this action was chosen")
    needs_kb: bool = Field(default=True, description="Whether the section agent should search the KB")
    search_hints: List[str] = Field(
        default_factory=list,
        description="Suggested KB search queries to guide the section agent",
    )
    estimated_confidence: float = Field(
        default=0.8, ge=0.0, le=1.0,
        description="Planner's confidence (0–1) that this section can be generated with available data",
    )


class GenerationPlan(BaseModel):
    """Structured plan produced by the planning agent."""
    model_config = ConfigDict(extra="forbid")

    section_strategies: List[SectionStrategy] = Field(
        description="One strategy entry per protocol section"
    )
    questions_for_user: List[str] = Field(
        default_factory=list,
        description=(
            "Critical missing information that must be answered before generation can proceed. "
            "Non-empty → job pauses for user input."
        ),
    )
    overall_confidence: float = Field(
        default=0.8, ge=0.0, le=1.0,
        description="Overall planner confidence that the document can be generated from available data",
    )
    planning_notes: str = Field(
        default="",
        description="Free-text notes summarising the planning rationale",
    )


# ---------------------------------------------------------------------------
# Agent class
# ---------------------------------------------------------------------------

PLANNING_AGENT_TYPE = "generate_new_documents_planner"


class GenerateDocPlannerAgent:
    """
    Wraps the pydantic-ai planning agent.

    Usage::

        planner = GenerateDocPlannerAgent()
        plan, thinking_steps = await planner.run(deps, trial_context_prompt)
    """

    def __init__(self) -> None:
        self._agent: Optional[Agent] = None

    async def run(
        self, deps: BatchSectionAgentDeps, prompt: str
    ) -> tuple[GenerationPlan, list[dict]]:
        agent = await self._get_or_create_agent(deps)

        await _broadcast(deps, "generation_job_status", action="my_trials_deliverables_generate_doc", status="planning", stage="planning", progress_pct=5)

        result = await agent.run(
            prompt,
            deps=deps,
            model_settings=self._model_settings(deps),
        )

        from _agents._common.generate.generate_doc_agent import GenerateDocAgent
        thinking_steps = GenerateDocAgent._extract_thinking(result)

        await _broadcast(deps, "generation_job_status", action="my_trials_deliverables_generate_doc", status="planning_complete", stage="planning", progress_pct=15)
        return result.output, thinking_steps

    # ------------------------------------------------------------------

    async def _get_or_create_agent(self, deps: BatchSectionAgentDeps) -> Agent:
        if self._agent is None:
            self._agent = self._build_agent(deps)
            self._register_tools()
        return self._agent

    def _build_agent(self, deps: BatchSectionAgentDeps) -> Agent:
        is_bedrock, bedrock_model = get_bedrock_model_config(deps.config.model_path)
        model = bedrock_model if is_bedrock else deps.config.model_path
        return Agent(
            model=model,
            system_prompt=deps.config.system_prompt,
            deps_type=BatchSectionAgentDeps,
            output_type=GenerationPlan,
            retries=2,
        )

    def _model_settings(self, deps: BatchSectionAgentDeps) -> Dict[str, Any]:
        return build_model_settings(
            model_path=deps.config.model_path,
            max_output_tokens=deps.config.max_output_tokens,
            temperature=deps.config.temperature,
            thinking_budget_tokens=deps.config.thinking_budget_tokens,
            has_structured_output=True,
        )

    def _register_tools(self) -> None:
        from typing import List

        @self._agent.tool(retries=2)
        async def search_knowledge_base(
            ctx: RunContext[BatchSectionAgentDeps],
            query: str,
            max_results: int = 5,
        ) -> List[Dict[str, Any]]:
            """Search knowledge base for trial precedents and regulatory guidance
            that should inform which sections need special treatment."""
            try:
                results = await ctx.deps.kb_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                return results or []
            except Exception as exc:
                logger.error("KB search in planner failed: %s", exc, exc_info=True)
                return []


async def make_planner_deps(
    *,
    db_session,
    deliverable_id: int,
    trial_id: int,
    org_id: int,
    user_id: int,
    job_id: int,
    step_id: int,
    kb_service,
    connection_id: str,
    section_context: str = "",
):
    """Resolve planner tool config and return ``BatchSectionAgentDeps``."""
    config_manager = AgentConfigManager(db_session)
    tool_cfg = await config_manager.get_tool_config(PLANNING_AGENT_TYPE)
    config = AgentRuntimeConfig(
        agent_type=PLANNING_AGENT_TYPE,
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
    return BatchSectionAgentDeps(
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
        section_context=section_context,
    )
