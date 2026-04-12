"""
Orchestrator agent factory.

Creates stateless pydantic-ai Agent instances for conversational orchestrators
(protocol_orchestrator, csr_orchestrator, etc.). Each call to
create_orchestrator_with_config() returns a fresh agent wired with:
  - Dynamic instructions (trial, deliverable, section context + conversation history)
  - Common tools (kb_search, follow_up_questions)
  - Specialist tools (loaded dynamically from DB)
  - Sub-agent delegations (loaded dynamically from DB)
"""
import logging
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict
from pydantic_ai import Agent, RunContext
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from common.sqlalchemy_models.my_trials._agent.chat import ConversationSummary, ConversationMessage
from _agents._agent_config import AgentConfigManager
from _agents._constants import (
    MAX_MESSAGES_WITH_SUMMARY, MAX_MESSAGES_NO_SUMMARY, CONTEXT_MESSAGE_TYPES,
    OUTPUT_BUDGET_SHORT, OUTPUT_BUDGET_MEDIUM, OUTPUT_BUDGET_LONG,
)
from _agents._context import fmt_trial_context, fmt_deliverable_context, fmt_section_context
from _agents._capability_factory import make_specialist_tool
from my_trials._util.utils_knowledge_base import KnowledgeBaseService
from common.utils.util_ml import get_bedrock_model_config

logger = logging.getLogger(__name__)


def estimate_output_budget(
    user_message: str,
    needs_specialist: bool,
    default_max: int = 8000,
) -> int:
    """
    Estimate appropriate output token budget based on query complexity.

    Specialist drafting uses the model's full max_output_tokens.
    Simple turns get a tighter budget for faster response and lower cost.
    """
    if needs_specialist:
        return default_max

    msg_words = len(user_message.split())

    if msg_words < 15:
        return OUTPUT_BUDGET_SHORT

    if msg_words < 60:
        return OUTPUT_BUDGET_MEDIUM

    return OUTPUT_BUDGET_LONG


class OrchestratorDeps(BaseModel):
    """Dependencies injected into orchestrator agents."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    config: Any                             # CachedAgentConfig — avoid circular import
    knowledge_base_service: KnowledgeBaseService
    db_session: AsyncSession

    deliverable_id: int
    section_id: int
    section_uq_id: Optional[str] = None

    user_id: Optional[int] = None
    org_id: Optional[int] = None

    conversation_id: Optional[int] = None
    conversation_history: Optional[str] = None

    # Callback for real-time specialist/sub-agent tool streaming.
    # Signature: async def ws_send(event: dict) -> None
    ws_send: Optional[Any] = None

    # Shared working memory — always available on conversational orchestrators.
    scratchpad: Optional[Any] = None        # ScratchpadService instance

    # Attached files/trials — loaded when user drags files into chat.
    attached_files: Optional[Any] = None    # AttachedFilesService instance


async def _prepare_conversation_history(
    conversation_id: int,
    db_session: AsyncSession,
) -> str:
    """Load recent messages (+ optional summary) for an orchestrator agent.

    Uses a sliding window to avoid feeding stale messages the summary already
    covers. Newest N messages are loaded in descending order then reversed to
    chronological for the agent.
    """
    context_parts: list[str] = []

    # Latest summary
    summary_stmt = (
        select(ConversationSummary)
        .where(ConversationSummary.conversation_id == conversation_id)
        .order_by(desc(ConversationSummary.created_at))
        .limit(1)
    )
    result = await db_session.execute(summary_stmt)
    latest_summary = result.scalar_one_or_none()

    if latest_summary:
        ts_stmt = select(ConversationMessage.created_at).where(
            ConversationMessage.id == latest_summary.end_message_id
        )
        ts_result = await db_session.execute(ts_stmt)
        last_ts = ts_result.scalar()
        msg_stmt = (
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.created_at > last_ts,
                ConversationMessage.message_type.in_(CONTEXT_MESSAGE_TYPES),
            )
            .order_by(desc(ConversationMessage.created_at))
            .limit(MAX_MESSAGES_WITH_SUMMARY)
        )
        context_parts += [
            "=== CONVERSATION SUMMARY ===",
            latest_summary.content,
            "=== RECENT MESSAGES SINCE SUMMARY ===",
        ]
    else:
        msg_stmt = (
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.message_type.in_(CONTEXT_MESSAGE_TYPES),
            )
            .order_by(desc(ConversationMessage.created_at))
            .limit(MAX_MESSAGES_NO_SUMMARY)
        )
        context_parts.append("=== CONVERSATION HISTORY ===")

    msg_result = await db_session.execute(msg_stmt)
    # Reverse to chronological order (query fetched newest-first for LIMIT)
    messages = list(reversed(msg_result.scalars().all()))
    for msg in messages:
        role = "User" if msg.role == "user" else "Assistant"
        context_parts.append(f"\n{role}: {msg.content}")

    return "\n".join(context_parts)


async def create_orchestrator_with_config(
    config: Any,  # CachedAgentConfig
    db_session: AsyncSession,
    deliverable_id: int,
    section_id: int,
    section_uq_id: Optional[str] = None,
    conversation_id: Optional[int] = None,
    knowledge_base_service: Optional[KnowledgeBaseService] = None,
    ws_send: Optional[Any] = None,
    scratchpad: Optional[Any] = None,
    delegation_depth: int = 0,
    user_message: Optional[str] = None,
    data_hub_ids: Optional[list[int]] = None,
    kb_ids: Optional[list[int]] = None,
    user_id: Optional[int] = None,
    org_id: Optional[int] = None,
) -> tuple[Agent, OrchestratorDeps, Any]:
    """
    Build a pydantic-ai Agent from a CachedAgentConfig with dynamic context.

    Returns (agent, deps, query_intent) ready for agent.run(message, deps=deps).
    query_intent is None when user_message is not provided.
    The agent is freshly created each call (stateless).

    Args:
        scratchpad: Optional ScratchpadService instance. Auto-created for
            conversational orchestrators if conversation_id is provided and
            scratchpad is None.
        delegation_depth: Current depth in agent-to-agent delegation chain.
            Prevents infinite recursion (max 3).
    """
    if knowledge_base_service is None:
        knowledge_base_service = KnowledgeBaseService(
            db_session=db_session,
            deliverable_id=deliverable_id,
            section_id=section_id,
        )

    conversation_history: Optional[str] = None
    if conversation_id:
        conversation_history = await _prepare_conversation_history(conversation_id, db_session)

    # Auto-create scratchpad for conversations if not provided
    if scratchpad is None and conversation_id:
        from my_trials._util.scratchpad_service import ScratchpadService
        scratchpad = ScratchpadService(db_session, 'conversation', conversation_id)

    # --- Attached files (drag-and-drop context) ---
    # New attachments are loaded from DB and merged with previously cached metadata.
    # On follow-up turns (no new IDs), metadata is loaded from scratchpad — zero DB queries.
    # Scratchpad stores full metadata (title, summary, type), not just refs.
    attached_files = None
    from my_trials._util.attached_files_service import AttachedFilesService

    has_new_files = bool(data_hub_ids or kb_ids)
    attached_files = AttachedFilesService(db_session)

    # Load previously cached metadata from scratchpad (if any).
    # ScratchpadService.set() wraps non-dict values as {"value": <data>},
    # so get() returns {"value": [...]} — unwrap before use.
    if scratchpad:
        stored_data = await scratchpad.get('attached_files')
        if isinstance(stored_data, dict) and "value" in stored_data:
            stored_data = stored_data["value"]
        if stored_data and isinstance(stored_data, list):
            attached_files.load_from_scratchpad_data(stored_data)

    # Load new attachments from DB and merge with existing
    if has_new_files:
        await attached_files.load_from_db(data_hub_ids, kb_ids)

    # Persist merged metadata to scratchpad (summaries cached, no re-reading)
    if attached_files.has_files() and scratchpad:
        await scratchpad.set('attached_files', attached_files.get_scratchpad_data(), written_by='system')
    elif not attached_files.has_files():
        attached_files = None  # No files at all — don't register tool

    deps = OrchestratorDeps(
        config=config,
        knowledge_base_service=knowledge_base_service,
        db_session=db_session,
        deliverable_id=deliverable_id,
        section_id=section_id,
        section_uq_id=section_uq_id,
        user_id=user_id,
        org_id=org_id,
        conversation_id=conversation_id,
        conversation_history=conversation_history,
        ws_send=ws_send,
        scratchpad=scratchpad,
        attached_files=attached_files,
    )

    is_bedrock, bedrock_model = get_bedrock_model_config(config.model_path)
    agent: Agent = Agent(
        model=bedrock_model if is_bedrock else config.model_path,
        system_prompt=config.system_prompt,
        deps_type=OrchestratorDeps,
        output_type=str,
        retries=2,
    )

    # --- Dynamic instructions ---

    @agent.instructions
    async def _add_background(ctx: RunContext[OrchestratorDeps]) -> str:
        trial_ctx = await fmt_trial_context(ctx.deps.deliverable_id, ctx.deps.db_session)
        deliv_ctx = await fmt_deliverable_context(ctx.deps.deliverable_id, ctx.deps.db_session)
        sec_ctx = await fmt_section_context(ctx.deps.section_id, ctx.deps.db_session)
        parts = [c for c in [trial_ctx, deliv_ctx, sec_ctx] if c]
        return "\n\n".join(parts) if parts else ""

    @agent.instructions
    async def _add_conversation(ctx: RunContext[OrchestratorDeps]) -> str:
        history = ctx.deps.conversation_history or ""
        if not history.strip():
            return ""
        return (
            f"=== CONVERSATION CONTEXT ===\n{history}\n\n"
            "=== YOUR ROLE ===\n"
            "Continue this conversation naturally. Build on what has been discussed. "
            "Reference previous decisions when relevant."
        )

    # --- Common tools ---

    @agent.tool(retries=1)
    async def get_knowledge_context(
        ctx: RunContext[OrchestratorDeps],
        query: str,
        max_results: int = 3,
    ) -> list[dict]:
        """Search the knowledge base for evidence-based recommendations (max 1 call per turn)."""
        try:
            results = await ctx.deps.knowledge_base_service.get_knowledge_context(
                query=query, k=max_results, min_similarity=20
            )
            return results or []
        except Exception as exc:
            logger.error(f"KB search failed: {exc}", exc_info=True)
            return []

    @agent.tool
    async def display_follow_up_questions(
        ctx: RunContext[OrchestratorDeps],
        questions: list[str],
    ) -> dict:
        """Suggest 2-3 questions the user could ask to deepen understanding."""
        return {"type": "follow_up_questions", "questions": questions}

    # --- Scratchpad tools (always available) ---

    @agent.tool
    async def read_scratchpad(
        ctx: RunContext[OrchestratorDeps],
        key: str,
    ) -> dict:
        """
        Read a value from the shared working memory (scratchpad).

        Use to recall previously stored decisions, evidence, preferences, or plans.
        Common keys: design_decisions, user_preferences, gathered_evidence,
        open_questions, current_plan, section_dependencies.
        """
        if not ctx.deps.scratchpad:
            return {"error": "Scratchpad not available"}
        value = await ctx.deps.scratchpad.get(key)
        return {"key": key, "value": value}

    # System-managed scratchpad keys — LLM cannot overwrite these.
    _SYSTEM_SCRATCHPAD_KEYS = frozenset({
        "attached_files",
        "generation_job_id",
        "generation_job_type",
        "validation_job_id",
        "trial_parameters",
    })

    @agent.tool
    async def write_scratchpad(
        ctx: RunContext[OrchestratorDeps],
        key: str,
        value: Any,
    ) -> str:
        """
        Write a value to the shared working memory (scratchpad).

        Use to persist important decisions, evidence, user preferences, or plans
        across conversation turns. Values persist for the entire conversation.
        Common keys: design_decisions, user_preferences, gathered_evidence,
        open_questions, current_plan, section_dependencies.

        RESERVED keys (cannot be written): attached_files, generation_job_id,
        generation_job_type, validation_job_id, trial_parameters.
        """
        if not ctx.deps.scratchpad:
            return "Scratchpad not available"
        if key in _SYSTEM_SCRATCHPAD_KEYS:
            return f"Key '{key}' is system-managed and cannot be overwritten."
        agent_id = ctx.deps.config.agent_type
        await ctx.deps.scratchpad.set(key, value, written_by=agent_id)
        return f"Saved '{key}' to working memory"

    # --- Trial parameter registry (cross-section coherence) ---
    # A structured canonical store of trial design parameters that all sections
    # must be consistent with. When a parameter changes, the agent can detect
    # which sections are affected.

    @agent.tool
    async def update_trial_parameter(
        ctx: RunContext[OrchestratorDeps],
        parameter_name: str,
        value: Any,
        affected_sections: list[str],
    ) -> str:
        """
        Record or update a canonical trial design parameter.

        Call this whenever the user makes a concrete design decision that other
        sections depend on. The parameter registry ensures cross-section consistency.

        Args:
            parameter_name: The parameter being set. Common parameters:
                primary_endpoint, secondary_endpoints, sample_size,
                randomization_ratio, treatment_arms, dosing_regimen,
                study_duration, target_population, dropout_rate,
                statistical_method, significance_level, power
            value: The decided value (string, number, or dict)
            affected_sections: Which sections this parameter impacts, e.g.
                ["objectives_endpoints", "statistical_considerations", "study_design"]

        Example:
            parameter_name="randomization_ratio"
            value="2:1 (active:placebo)"
            affected_sections=["study_design", "statistical_considerations", "eligibility_criteria"]
        """
        if not ctx.deps.scratchpad:
            return "Scratchpad not available"

        # Read existing registry
        registry = await ctx.deps.scratchpad.get('trial_parameters')
        if not isinstance(registry, dict):
            registry = {}

        # Check if this parameter changed (detect conflicts)
        old_value = registry.get(parameter_name, {}).get('value')
        is_update = old_value is not None and str(old_value) != str(value)

        registry[parameter_name] = {
            'value': value,
            'affected_sections': affected_sections,
        }

        agent_id = ctx.deps.config.agent_type
        await ctx.deps.scratchpad.set('trial_parameters', registry, written_by=agent_id)

        if is_update:
            return (
                f"Updated '{parameter_name}' from '{old_value}' to '{value}'. "
                f"IMPORTANT: This change affects sections: {', '.join(affected_sections)}. "
                f"Review these sections for consistency."
            )
        return f"Recorded '{parameter_name}' = '{value}' (affects: {', '.join(affected_sections)})"

    @agent.tool
    async def check_parameter_consistency(
        ctx: RunContext[OrchestratorDeps],
    ) -> str:
        """
        Check all trial parameters for cross-section consistency issues.

        Call this after making multiple design decisions, before drafting sections,
        or when the user asks about consistency. Returns a list of potential
        conflicts between parameters that affect overlapping sections.
        """
        if not ctx.deps.scratchpad:
            return "Scratchpad not available"

        registry = await ctx.deps.scratchpad.get('trial_parameters')
        if not registry or not isinstance(registry, dict):
            return "No trial parameters recorded yet. As design decisions are made, use update_trial_parameter to record them."

        # Build section → parameter map to detect overlapping dependencies
        section_params: dict[str, list[str]] = {}
        for param_name, param_data in registry.items():
            for section in param_data.get('affected_sections', []):
                section_params.setdefault(section, []).append(param_name)

        # Report sections with multiple parameter dependencies (potential conflict zones)
        report_parts = [f"**Trial Parameter Registry** ({len(registry)} parameters recorded)\n"]

        for param_name, param_data in registry.items():
            report_parts.append(
                f"- **{param_name}**: {param_data['value']} "
                f"(affects: {', '.join(param_data.get('affected_sections', []))})"
            )

        # Identify high-coupling sections (depend on 3+ parameters)
        high_coupling = {s: params for s, params in section_params.items() if len(params) >= 3}
        if high_coupling:
            report_parts.append("\n**High-coupling sections** (depend on 3+ parameters — review carefully):")
            for section, params in high_coupling.items():
                report_parts.append(f"- {section}: depends on {', '.join(params)}")

        return "\n".join(report_parts)

    # --- Scratchpad context injection ---

    @agent.instructions
    async def _add_scratchpad_context(ctx: RunContext[OrchestratorDeps]) -> str:
        if not ctx.deps.scratchpad:
            return ""
        summary = await ctx.deps.scratchpad.get_summary()
        return summary

    # --- Attached files context injection + tool ---

    @agent.instructions
    async def _add_attached_files_context(ctx: RunContext[OrchestratorDeps]) -> str:
        if not ctx.deps.attached_files:
            return ""
        return ctx.deps.attached_files.get_summaries_text()

    if attached_files and attached_files.has_files():
        @agent.tool
        async def search_attached_file(
            ctx: RunContext[OrchestratorDeps],
            file_ref: str,
            query: str,
        ) -> str:
            """
            Search within an attached file for specific content.

            Uses semantic search over the file's chunked embeddings — returns only
            the most relevant sections, not the entire document. Efficient even for
            200+ page documents.

            Args:
                file_ref: File reference from the ATTACHED FILES list (e.g., 'dh:42' or 'kb:15')
                query: What to search for within the file (e.g., 'eligibility criteria',
                       'primary endpoint definition', 'dosing regimen')
            """
            if not ctx.deps.attached_files:
                return "No files attached."
            return await ctx.deps.attached_files.search_file_content(file_ref, query)

        logger.info("Registered search_attached_file tool (%d files)", len(attached_files.get_file_refs()))

    # --- Adaptive tool loading (Haiku pre-classification) ---
    # Only load specialist tools and sub-agents when the query signals
    # drafting/generation intent. Saves ~1-2K tokens on simple Q&A turns.

    load_specialists = True  # default: load everything
    query_intent = None
    if user_message:
        from _agents._intent_classifier import classify_query_intent
        query_intent = await classify_query_intent(user_message)
        load_specialists = query_intent.needs_specialist
        logger.info(
            "Intent: needs_specialist=%s complexity=%s",
            query_intent.needs_specialist, query_intent.complexity,
        )

    config_manager = AgentConfigManager(db_session)
    agent_tools = await config_manager.get_agent_tools(config.agent_type)

    specialist_count = 0
    if load_specialists:
        for tc in agent_tools:
            if tc.tool_category != 'specialist':
                continue
            agent.tool(make_specialist_tool(tc, config.model_path))
            specialist_count += 1
            logger.debug(f"Registered specialist tool '{tc.tool_name}' on orchestrator")

        # --- Sub-agent delegations (loaded dynamically from DB) ---
        from _agents._capability_factory import make_sub_agent_tool

        sub_agents = await config_manager.get_agent_sub_agents(config.agent_type)
        for sa_config in sub_agents:
            agent.tool(make_sub_agent_tool(sa_config, ws_send, delegation_depth))
            logger.debug(f"Registered sub-agent '{sa_config.agent_type}' on orchestrator")
    else:
        sub_agents = []
        logger.info("Skipped specialist/sub-agent tools (simple query)")

    # --- Pipeline trigger tools (generate + validate orchestrators) ---
    if config.agent_type == 'generate_document_orchestrator':
        from _agents._runtime.generate.generate_orchestrator_tools import register_generate_tools
        register_generate_tools(agent)

    if config.agent_type == 'validator_orchestrator':
        from _agents._runtime.validate.validate_orchestrator_tools import register_validate_tools
        register_validate_tools(agent)

    # --- Conversational planner tool (registered on complex queries) ---
    # Gives the orchestrator a structured Plan → Execute loop for multi-part
    # requests. The plan is written to scratchpad so it persists across tool calls.
    is_complex = query_intent and query_intent.complexity == 'complex'
    if is_complex and load_specialists:
        from _agents._runtime.planning.conversational_planner import create_response_plan, plan_to_scratchpad_dict
        from _agents._constants import MODEL_PLANNING_PATH

        # Collect available tool names so the planner knows what's available
        _available_tool_names = [tc.tool_name for tc in agent_tools if tc.tool_category == 'specialist']
        _available_tool_names.append("get_knowledge_context")

        @agent.tool
        async def plan_response(
            ctx: RunContext[OrchestratorDeps],
            query: str,
        ) -> str:
            """
            Create an execution plan for a complex, multi-part request.

            MANDATORY: Call this FIRST when the user's request involves multiple
            sections, cross-referencing, or requires several tool calls in a
            specific order. You MUST follow the returned plan — do not skip steps,
            do not reorder, do not add steps not in the plan.

            After calling this, execute each step in order. Before each tool call,
            state which step you are executing (e.g., "Step 2: Searching KB for
            endpoint precedent..."). After the last step, summarize outcomes.

            Do NOT call this for simple questions or single-section requests.
            """
            plan = await create_response_plan(query, _available_tool_names, MODEL_PLANNING_PATH)
            agent_id = ctx.deps.config.agent_type
            if ctx.deps.scratchpad:
                await ctx.deps.scratchpad.set(
                    'current_plan',
                    plan_to_scratchpad_dict(plan),
                    written_by=agent_id,
                )

            # Build numbered step list with tool names for structural tracking
            step_lines = []
            for step in plan.steps:
                tool_hint = f" [{step.tool_name}]" if step.tool_name else ""
                step_lines.append(f"  {step.index}. {step.action}{tool_hint}")
            numbered_steps = "\n".join(step_lines)
            gaps = ", ".join(plan.information_gaps) if plan.information_gaps else "None"

            return (
                f"EXECUTION PLAN ({plan.complexity} complexity)\n"
                f"Approach: {plan.approach}\n\n"
                f"Steps (execute in order, do NOT skip):\n{numbered_steps}\n\n"
                f"Information gaps: {gaps}\n\n"
                f"Plan is now being tracked. Each tool call will be checked against "
                f"the plan — out-of-order calls will generate a warning.\n\n"
                f"BEGIN EXECUTION NOW. Before each tool call, state: "
                f"'Step N: [action]'. After the last step, summarize all outcomes."
            )

        logger.info("Registered plan_response tool (complex query detected)")

    logger.info(
        f"Created orchestrator agent for deliverable {deliverable_id}, section {section_id} "
        f"with {specialist_count} specialist tool(s), {len(sub_agents)} sub-agent(s)"
    )
    return agent, deps, query_intent
