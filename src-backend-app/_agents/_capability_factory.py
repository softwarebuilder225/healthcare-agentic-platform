"""
Capability factories for orchestrator agents.

Creates tool closures that wrap specialist sub-agents (LLM-backed tools)
and sub-agent delegations (agent-to-agent). Each closure is registered
on the orchestrator via pydantic-ai's agent.tool() mechanism.
"""
import logging
from typing import Any, Callable

from pydantic_ai import Agent, RunContext
from common.utils.util_ml import get_bedrock_model_config, build_model_settings

logger = logging.getLogger(__name__)


def make_specialist_tool(
    tool_cfg: Any,
    fallback_model_path: str,
) -> Callable:
    """
    Create a tool closure that delegates to a specialist sub-agent.

    The specialist receives only:
      - Its own system prompt (from DB — domain expertise)
      - The orchestrator's query (focused task description)
      - Scratchpad summary (structured decisions, lightweight)
      - kb_search tool (may need evidence lookup)

    It does NOT receive trial/deliverable/section context or conversation
    history — the orchestrator already paid for that context and composes
    a focused query that carries the relevant information.

    Args:
        tool_cfg: ToolRuntimeConfig from DB.
        fallback_model_path: Model to use if tool_cfg.model_path is None.

    Returns:
        An async callable suitable for agent.tool() registration.
    """
    # Avoid circular import — OrchestratorDeps is defined in _orchestrator.py
    from _agents._orchestrator import OrchestratorDeps

    tool_model_path = tool_cfg.model_path or fallback_model_path
    tool_system_prompt = (
        tool_cfg.system_prompt
        or f"You are a specialist for {tool_cfg.tool_name.replace('_', ' ')}."
    )
    tool_description = tool_cfg.description or f"Specialist: {tool_cfg.tool_name}"

    # Resolve model once at registration time
    _is_bedrock, _bedrock_model = get_bedrock_model_config(tool_model_path)
    _tool_model = _bedrock_model if _is_bedrock else tool_model_path
    _model_settings: dict = build_model_settings(
        model_path=tool_model_path,
        max_output_tokens=tool_cfg.max_output_tokens,
        temperature=tool_cfg.temperature if tool_cfg.temperature is not None else 0.0,
    )

    async def _specialist(ctx: RunContext[OrchestratorDeps], query: str) -> str:
        temp_agent: Agent = Agent(
            model=_tool_model,
            system_prompt=tool_system_prompt,
            deps_type=OrchestratorDeps,
            output_type=str,
            retries=2,
        )

        @temp_agent.tool(retries=1)
        async def get_knowledge_context(
            ctx2: RunContext[OrchestratorDeps],
            query: str,
            max_results: int = 3,
        ) -> list[dict]:
            """Search the knowledge base for evidence-based recommendations."""
            try:
                results = await ctx2.deps.knowledge_base_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                return results or []
            except Exception as exc:
                logger.error(f"KB search in specialist tool failed: {exc}", exc_info=True)
                return []

        # --- Plan tracking: check if this tool call matches the active plan ---
        # Warns on deviation but does NOT block — the LLM needs flexibility.
        plan_warning = None
        if ctx.deps.scratchpad:
            try:
                from _agents._runtime.planning.conversational_planner import advance_plan_step
                plan_warning = await advance_plan_step(ctx.deps.scratchpad, tool_cfg.tool_name)
            except Exception:
                pass  # Plan tracking is best-effort

        # Build focused prompt: scratchpad (if available) + task query only.
        context_parts = []
        if ctx.deps.scratchpad:
            scratchpad_summary = await ctx.deps.scratchpad.get_summary()
            if scratchpad_summary:
                context_parts.append(scratchpad_summary)
        if plan_warning:
            context_parts.append(f"=== PLAN WARNING ===\n{plan_warning}")
        context_parts.append(f"=== TASK ===\n{query}")
        full_prompt = "\n\n".join(context_parts)

        ws_send = ctx.deps.ws_send

        # Notify caller that this specialist tool is running
        if ws_send:
            await ws_send({
                "type": "SPECIALIST_TOOL_CALL",
                "tool_name": tool_cfg.tool_name,
                "query": query,
            })

        # Stream specialist output in real-time
        result_text = ""
        try:
            async with temp_agent.run_stream(
                full_prompt, deps=ctx.deps, model_settings=_model_settings
            ) as streamed:
                async for delta in streamed.stream_text(delta=True):
                    result_text += delta
                    if ws_send:
                        await ws_send({
                            "type": "SPECIALIST_TEXT_DELTA",
                            "tool_name": tool_cfg.tool_name,
                            "delta": delta,
                        })
        except Exception as _stream_exc:
            # Always emit SPECIALIST_TOOL_RESULT so agent_parts stays balanced
            logger.error(
                "Specialist '%s' stream failed after %d chars: %s",
                tool_cfg.tool_name, len(result_text), _stream_exc,
            )
            if ws_send:
                await ws_send({
                    "type": "SPECIALIST_TOOL_RESULT",
                    "tool_name": tool_cfg.tool_name,
                    "content": result_text,
                })
            raise

        if ws_send:
            await ws_send({
                "type": "SPECIALIST_TOOL_RESULT",
                "tool_name": tool_cfg.tool_name,
                "content": result_text,
            })

        return result_text

    _specialist.__name__ = tool_cfg.tool_name
    _specialist.__doc__ = tool_description
    return _specialist


MAX_DELEGATION_DEPTH = 3


def make_sub_agent_tool(
    sub_agent_config: Any,
    parent_ws_send: Any,
    current_depth: int = 0,
) -> Callable:
    """
    Create a tool closure that delegates to another orchestrator agent.

    Sub-agent context strategy (hybrid approach):
      - Inherits parent's scratchpad (structured decisions, evidence, preferences)
      - Does NOT get raw conversation history
      - Parent orchestrator composes a focused query string describing what it needs

    Args:
        sub_agent_config: SubAgentRuntimeConfig from DB.
        parent_ws_send: WebSocket callback for streaming.
        current_depth: Current delegation depth (prevents infinite recursion).

    Returns:
        An async callable suitable for agent.tool() registration.
    """
    from _agents._orchestrator import OrchestratorDeps

    agent_description = sub_agent_config.description or f"Delegate to {sub_agent_config.agent_type}"
    max_depth = sub_agent_config.delegation_config.get("max_depth", MAX_DELEGATION_DEPTH)

    async def _sub_agent(ctx: RunContext[OrchestratorDeps], query: str) -> str:
        if current_depth >= max_depth:
            return f"Error: Maximum delegation depth ({max_depth}) reached. Cannot delegate further."

        from _agents._orchestrator import create_orchestrator_with_config

        sub_agent, sub_deps, _ = await create_orchestrator_with_config(
            config=sub_agent_config,
            db_session=ctx.deps.db_session,
            deliverable_id=ctx.deps.deliverable_id,
            section_id=ctx.deps.section_id,
            conversation_id=None,
            knowledge_base_service=ctx.deps.knowledge_base_service,
            ws_send=parent_ws_send,
            scratchpad=ctx.deps.scratchpad,
            delegation_depth=current_depth + 1,
        )

        if parent_ws_send:
            await parent_ws_send({
                "type": "SUBAGENT_TOOL_CALL",
                "agent_name": sub_agent_config.agent_type,
                "query": query,
            })

        result_text = ""
        try:
            _sub_model_settings = build_model_settings(
                model_path=sub_agent_config.model_path,
                max_output_tokens=sub_agent_config.max_output_tokens,
                temperature=sub_agent_config.temperature,
            )
            async with sub_agent.run_stream(
                query, deps=sub_deps, model_settings=_sub_model_settings
            ) as streamed:
                async for delta in streamed.stream_text(delta=True):
                    result_text += delta
                    if parent_ws_send:
                        await parent_ws_send({
                            "type": "SUBAGENT_TEXT_DELTA",
                            "agent_name": sub_agent_config.agent_type,
                            "delta": delta,
                        })
        except Exception as exc:
            logger.error(
                "Sub-agent '%s' stream failed after %d chars: %s",
                sub_agent_config.agent_type, len(result_text), exc,
            )
            if parent_ws_send:
                await parent_ws_send({
                    "type": "SUBAGENT_TOOL_RESULT",
                    "agent_name": sub_agent_config.agent_type,
                    "content": result_text,
                })
            raise

        if parent_ws_send:
            await parent_ws_send({
                "type": "SUBAGENT_TOOL_RESULT",
                "agent_name": sub_agent_config.agent_type,
                "content": result_text,
            })

        return result_text

    _sub_agent.__name__ = sub_agent_config.agent_type
    _sub_agent.__doc__ = agent_description
    return _sub_agent
