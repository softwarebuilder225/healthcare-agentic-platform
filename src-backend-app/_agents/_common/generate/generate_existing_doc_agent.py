"""
Existing-document Generation Planner Agent.

Given an uploaded (80–90% complete) Word document and the approved DB chat
drafts, this agent proposes which sections should be replaced and always emits
``questions_for_user`` so the user can confirm before anything is patched.

The orchestrator stores the plan in ``agent_jobs.job_context`` and sets
``status = paused_for_input`` until the user approves via the REST PATCH route.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent, RunContext

from _agents._agent_config import AgentConfigManager
from _agents._common.generate.generate_doc_agent import (
    GenerateDocAgentDeps as BatchSectionAgentDeps,
    _broadcast,
)
from common.utils.util_ml import get_bedrock_model_config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Output model
# ---------------------------------------------------------------------------

REPLACEMENT_ACTIONS = Literal["replace", "keep", "merge", "flag_conflict"]


class ProposedReplacement(BaseModel):
    """Planning agent's proposal for a single section in the existing document."""
    model_config = ConfigDict(extra="forbid")

    section_type: str = Field(description="SectionType enum value")
    section_title: str = Field(description="Section heading as it appears in the uploaded document")
    existing_summary: str = Field(
        description="2–3 sentence summary of the content currently in the uploaded document"
    )
    new_summary: str = Field(
        description="2–3 sentence summary of the approved DB draft for this section"
    )
    diff_reason: str = Field(
        description="Why the two versions differ (scope change, new data, regulatory update, …)"
    )
    proposed_action: REPLACEMENT_ACTIONS = Field(
        description=(
            "replace — overwrite with DB draft; "
            "keep — existing content is acceptable; "
            "merge — incorporate both (requires human review); "
            "flag_conflict — significant semantic conflict, needs user decision"
        )
    )
    conflict_severity: Literal["none", "minor", "major"] = Field(
        default="none",
        description="Severity of the semantic conflict between existing and DB draft content",
    )
    uncertain_fields: List[str] = Field(
        default_factory=list,
        description="Field names that should be yellow-highlighted after replacement",
    )


class ExistingDocPlan(BaseModel):
    """Structured plan for surgical replacement of an existing document."""
    model_config = ConfigDict(extra="forbid")

    proposed_replacements: List[ProposedReplacement] = Field(
        description="One entry per section in the uploaded document"
    )
    questions_for_user: List[str] = Field(
        description=(
            "Questions the user MUST answer before generation proceeds. "
            "For existing-doc mode this list is ALWAYS non-empty — "
            "the user must confirm which replacements to apply."
        )
    )
    overall_confidence: float = Field(
        default=0.8, ge=0.0, le=1.0,
        description="Planner's overall confidence in the proposed replacements",
    )
    planning_notes: str = Field(
        default="",
        description="Free-text notes summarising the diff analysis",
    )


# ---------------------------------------------------------------------------
# Agent class
# ---------------------------------------------------------------------------

EXISTING_DOC_PLANNER_AGENT_TYPE = "generate_existing_documents"


class GenerateExistingDocAgent:
    """
    Wraps the pydantic-ai existing-document planning agent.

    Usage::

        planner = GenerateExistingDocAgent()
        plan, thinking_steps = await planner.run(deps, comparison_prompt)
    """

    def __init__(self) -> None:
        self._agent: Optional[Agent] = None

    async def run(
        self, deps: BatchSectionAgentDeps, prompt: str
    ) -> tuple[ExistingDocPlan, list[dict]]:
        agent = await self._get_or_create_agent(deps)

        await _broadcast(deps, "generation_job_status", status="planning", stage="planning", progress_pct=5)

        result = await agent.run(
            prompt,
            deps=deps,
            model_settings=self._model_settings(deps),
        )

        from _agents._common.generate.generate_doc_agent import GenerateDocAgent
        thinking_steps = GenerateDocAgent._extract_thinking(result)

        await _broadcast(
            deps,
            "generation_job_status",
            status="paused_for_input",
            stage="planning",
            progress_pct=20,
        )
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
            output_type=ExistingDocPlan,
            retries=2,
        )

    def _model_settings(self, deps: BatchSectionAgentDeps) -> Dict[str, Any]:
        settings: Dict[str, Any] = {
            "max_tokens": deps.config.max_output_tokens,
            "temperature": deps.config.temperature,
        }
        is_bedrock, _ = get_bedrock_model_config(deps.config.model_path)
        if is_bedrock and deps.config.thinking_budget_tokens:
            settings["bedrock_additional_model_requests_fields"] = {
                "thinking": {"type": "enabled", "budget_tokens": deps.config.thinking_budget_tokens}
            }
        return settings

    def _register_tools(self) -> None:
        from typing import List

        @self._agent.tool(retries=2)
        async def search_knowledge_base(
            ctx: RunContext[BatchSectionAgentDeps],
            query: str,
            max_results: int = 4,
        ) -> List[Dict[str, Any]]:
            """Search the knowledge base for relevant prior art, regulatory
            guidance or in-house precedents to inform the diff analysis."""
            try:
                results = await ctx.deps.kb_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                return results or []
            except Exception as exc:
                logger.error("KB search in existing-doc planner failed: %s", exc, exc_info=True)
                return []


async def make_existing_doc_planner_deps(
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
    """Resolve existing-doc planner config and return ``BatchSectionAgentDeps``."""
    config_manager = AgentConfigManager(db_session)
    config = await config_manager.get_agent_config(deliverable_id, EXISTING_DOC_PLANNER_AGENT_TYPE)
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
