"""
Conversational response planner.

Fast (~1-2s) structured LLM call that produces a ResponsePlan with typed
PlanStep objects. Each step tracks status (pending/executing/complete/skipped)
for structural plan enforcement.

The orchestrator follows the plan; specialist tools check it before executing
and warn on deviation (but don't block — the LLM needs flexibility to adapt).
"""
import logging
from typing import List, Literal, Optional

from pydantic import BaseModel
from pydantic_ai import Agent

from common.utils.util_ml import get_bedrock_model_config

logger = logging.getLogger(__name__)


class PlanStep(BaseModel):
    """A single step in a response plan with execution tracking."""
    index: int
    action: str                                           # human-readable description
    tool_name: Optional[str] = None                       # which tool to call (None = direct answer)
    status: Literal['pending', 'executing', 'complete', 'skipped'] = 'pending'


class ResponsePlan(BaseModel):
    """Structured plan for how to respond to a complex query."""
    complexity: Literal['simple', 'moderate', 'complex']
    approach: str
    steps: List[PlanStep]
    information_gaps: List[str]


PLANNER_SYSTEM_PROMPT = """You are a response planning assistant for a regulatory document writing platform.
Given a user query and available tools, produce a structured execution plan.

Rules:
- Each step must have an index (1-based), action description, and tool_name if applicable
- tool_name must exactly match one of the available tools, or be null for direct-answer steps
- Order steps logically — information-gathering before synthesis, KB search before drafting
- Identify information gaps that might require user clarification
- Be concise — this plan drives execution, not the user

Complexity guide:
- simple: direct answer, 0-1 steps
- moderate: 1-2 tool calls
- complex: 3+ tool calls, cross-referencing, or multi-section work"""


async def create_response_plan(
    query: str,
    available_tools: List[str],
    model_path: str,
) -> ResponsePlan:
    """
    Fast structured LLM call to plan a response.

    Returns ResponsePlan with typed PlanStep objects, each tracking execution status.
    """
    is_bedrock, bedrock_model = get_bedrock_model_config(model_path)
    planner = Agent(
        model=bedrock_model if is_bedrock else model_path,
        output_type=ResponsePlan,
        system_prompt=PLANNER_SYSTEM_PROMPT,
        retries=1,
    )

    prompt = (
        f"User query: {query}\n\n"
        f"Available tools: {', '.join(available_tools)}\n\n"
        "Produce a response plan."
    )

    result = await planner.run(prompt)
    return result.output


def plan_to_scratchpad_dict(plan: ResponsePlan) -> dict:
    """Serialize a ResponsePlan for scratchpad storage."""
    return {
        "complexity": plan.complexity,
        "approach": plan.approach,
        "steps": [
            {
                "index": s.index,
                "action": s.action,
                "tool_name": s.tool_name,
                "status": s.status,
            }
            for s in plan.steps
        ],
        "information_gaps": plan.information_gaps,
    }


async def advance_plan_step(
    scratchpad,
    tool_name: str,
) -> Optional[str]:
    """
    Check the active plan and advance tracking when a tool is called.

    Returns:
        None if no plan exists or tool matches the next pending step.
        A warning string if the tool call is out of order (does NOT block execution).
    """
    plan_data = await scratchpad.get('current_plan')
    if not plan_data or not isinstance(plan_data, dict):
        return None

    steps = plan_data.get('steps', [])
    if not steps:
        return None

    # Find the next pending step
    next_pending = None
    next_pending_idx = None
    for i, step in enumerate(steps):
        if step.get('status') == 'pending':
            next_pending = step
            next_pending_idx = i
            break

    if next_pending is None:
        return None  # All steps complete, no tracking needed

    # Check if the tool call matches the expected next step
    expected_tool = next_pending.get('tool_name')
    warning = None

    if expected_tool and expected_tool != tool_name:
        # Out-of-order call — warn but don't block
        warning = (
            f"Plan deviation: expected step {next_pending['index']} "
            f"({expected_tool}) but got {tool_name}. Proceeding anyway."
        )
        logger.warning(warning)

    # Mark the matching step as executing (or the next pending if out-of-order)
    # Find the step that matches this tool_name
    matched = False
    for step in steps:
        if step.get('tool_name') == tool_name and step.get('status') == 'pending':
            step['status'] = 'complete'
            matched = True
            break

    if not matched and next_pending_idx is not None:
        # No exact match — mark next pending as complete anyway (tool might be unnamed)
        steps[next_pending_idx]['status'] = 'complete'

    plan_data['steps'] = steps
    await scratchpad.set('current_plan', plan_data, written_by='plan_tracker')

    return warning
