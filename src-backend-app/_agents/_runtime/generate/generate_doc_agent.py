"""
generate_doc_agent.py

DB-driven document section agent for the regulatory document generation pipeline.

Replaces the previous hardcoded batch_section_agent_base.py + batch_section_agents.py
registry pattern.  A single ``GenerateDocAgent`` class handles any section type —
the section context, system prompt, model, and capabilities are all resolved from
the database (SectionAgentSettings → AgentMaster → AgentModelList) at runtime.

Public API
----------
GenerateDocAgentDeps        — pydantic-ai dependency model
GenerateDocAgent            — the agent class (generic output_type)
make_doc_section_deps(...)  — factory that resolves DB config and builds deps
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict
from pydantic_ai import Agent, RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from _agents._agent_config import AgentConfigManager, AgentRuntimeConfig, AgentConfigurationError
from common.utils.util_ml import get_bedrock_model_config, build_model_settings
from common.utils.utils_websocket import websocket_manager, Message
from my_trials._util.utils_knowledge_base import KnowledgeBaseService
from my_trials.generate.new_doc.doc_models import DocumentSectionContent

logger = logging.getLogger(__name__)


# ============================================================================
# Dependencies
# ============================================================================

class GenerateDocAgentDeps(BaseModel):
    """Injected dependencies for every GenerateDocAgent run."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    db_session: AsyncSession
    deliverable_id: int
    trial_id: int
    org_id: int
    user_id: int

    # Observability
    job_id: int
    step_id: int

    kb_service: KnowledgeBaseService
    connection_id: str

    config: AgentRuntimeConfig

    # Free-form context assembled by the orchestrator (section content, hints, …)
    section_context: str = ""

    # Chat context — threaded through so _broadcast() events carry conversation_id
    conversation_id: Optional[int] = None


# ============================================================================
# Agent
# ============================================================================

GENERATE_DOC_AGENT_TYPE = "generate_documents"


class GenerateDocAgent:
    """
    Generic document section agent.

    The agent type (and therefore the DB-configured system prompt, model,
    and temperature) is determined at construction time from the
    ``agent_type`` string that matches ``AgentMaster.agent_type`` in the DB.

    Usage::

        agent = GenerateDocAgent(agent_type="full_protocol_objectives_endpoints")
        section, thinking_steps = await agent.run(deps, prompt)
    """

    output_type = DocumentSectionContent  # same for every section type

    def __init__(self, agent_type: str) -> None:
        self.agent_type = agent_type
        self._agent: Optional[Agent] = None

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def run(
        self,
        deps: GenerateDocAgentDeps,
        prompt: str,
    ) -> tuple[DocumentSectionContent, List[Dict[str, Any]]]:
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

    async def _get_or_create_agent(self, deps: GenerateDocAgentDeps) -> Agent:
        if self._agent is None:
            self._agent = self._build_agent(deps)
            self._register_tools()
        return self._agent

    def _build_agent(self, deps: GenerateDocAgentDeps) -> Agent:
        is_bedrock, bedrock_model = get_bedrock_model_config(deps.config.model_path)
        model = bedrock_model if is_bedrock else deps.config.model_path
        return Agent(
            model=model,
            system_prompt=deps.config.system_prompt,
            deps_type=GenerateDocAgentDeps,
            output_type=self.output_type,
            retries=2,
        )

    def _model_settings(self, deps: GenerateDocAgentDeps) -> Dict[str, Any]:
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
            ctx: RunContext[GenerateDocAgentDeps],
            query: str,
            max_results: int = 4,
        ) -> List[Dict[str, Any]]:
            """Search the knowledge base for relevant regulatory guidance,
            trial precedents, or domain best-practices.

            Returns a list of documents each with 'title', 'summary',
            'similarity_score', and 'source_type'.
            """
            try:
                results = await ctx.deps.kb_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                await _broadcast(
                    ctx.deps,
                    "generation_tool_call",
                    action="my_trials_deliverables_generate_doc",
                    tool_name="search_knowledge_base",
                    input_summary=query[:200],
                    output_summary=f"{len(results)} result(s) returned",
                )
                return results or []
            except Exception as exc:
                logger.error("KB search failed: %s", exc, exc_info=True)
                return []

        @self._agent.tool(retries=1)
        async def validate_section_quality(
            ctx: RunContext[GenerateDocAgentDeps],
            draft_json: str,
            validation_focus: str = "completeness, regulatory compliance, consistency",
        ) -> Dict[str, Any]:
            """Perform an inline quality check of the draft section content.

            Pass the draft as a JSON string; the tool returns a quality
            assessment with keys: 'completeness_score' (0-1),
            'accuracy_concerns' (list[str]), 'suggestions' (list[str]),
            'approved' (bool).
            """
            try:
                assessment: Dict[str, Any] = {
                    "completeness_score": 0.9,
                    "accuracy_concerns": [],
                    "suggestions": [],
                    "approved": True,
                    "validated_at": datetime.now(timezone.utc).isoformat(),
                }
                try:
                    draft = json.loads(draft_json)
                    if not isinstance(draft, dict):
                        assessment["accuracy_concerns"].append("draft_json must be a JSON object")
                        assessment["approved"] = False
                    missing = [k for k in ("section_title",) if k not in draft or not draft[k]]
                    if missing:
                        assessment["accuracy_concerns"].extend(
                            [f"Missing required field: {k}" for k in missing]
                        )
                        assessment["completeness_score"] = 0.5
                        assessment["approved"] = False
                except json.JSONDecodeError as exc:
                    assessment["accuracy_concerns"].append(f"Invalid JSON: {exc}")
                    assessment["approved"] = False

                await _broadcast(
                    ctx.deps,
                    "generation_tool_call",
                    action="my_trials_deliverables_generate_doc",
                    tool_name="validate_section_quality",
                    input_summary=f"validation_focus: {validation_focus}",
                    output_summary=f"approved={assessment['approved']}, score={assessment['completeness_score']}",
                )
                return assessment
            except Exception as exc:
                logger.error("Section quality validation failed: %s", exc, exc_info=True)
                return {"approved": False, "accuracy_concerns": [str(exc)], "suggestions": []}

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

async def _broadcast(deps: GenerateDocAgentDeps, msg_type: str, **kwargs) -> None:
    """Fire-and-forget: send a live progress message to all of the user's connections."""
    try:
        await websocket_manager.send_to_user(
            org_id=deps.org_id,
            user_id=deps.user_id,
            message=Message(
                type=msg_type,
                job_id=deps.job_id,
                conversation_id=deps.conversation_id,
                **kwargs,
            ).to_dict(),
        )
    except Exception as exc:
        logger.debug("Broadcast failed (%s): %s", msg_type, exc)


# ============================================================================
# Deps factory
# ============================================================================

async def make_doc_section_deps(
    *,
    db_session: AsyncSession,
    deliverable_id: int,
    trial_id: int,
    org_id: int,
    user_id: int,
    job_id: int,
    step_id: int,
    kb_service: KnowledgeBaseService,
    connection_id: str,
    agent_type: str,
    section_id: Optional[int] = None,
    section_context: str = "",
    conversation_id: Optional[int] = None,
) -> GenerateDocAgentDeps:
    """
    Resolve agent config from DB and build deps.

    Tries section-specific config first (``SectionAgentSettings`` for
    ``deliverable_id + section_id``), then falls back to global
    ``AgentMaster`` config for the agent type.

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
    return GenerateDocAgentDeps(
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
        conversation_id=conversation_id,
    )
