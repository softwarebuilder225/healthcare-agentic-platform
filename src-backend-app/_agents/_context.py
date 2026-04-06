"""
Shared context-formatting helpers for agent instructions.

These pure async functions fetch and format trial, deliverable, and section
context for injection into agent system prompts. Used by both BaseSectionAgent
methods and the standalone orchestrator factory.
"""
from sqlalchemy.ext.asyncio import AsyncSession

from my_trials._util.utils_conversation import (
    get_trial_context_for_deliverable,
    get_deliverable_context,
    get_section_context,
)


async def fmt_trial_context(deliverable_id: int, db_session: AsyncSession) -> str:
    """Format trial-level metadata (title, conditions) for agent context."""
    trial_info = await get_trial_context_for_deliverable(db_session, deliverable_id)
    if not trial_info:
        return ""
    parts = ["=== TRIAL BACKGROUND INFORMATION ==="]
    if trial_info.get("title"):
        parts.append(f"\nTrial Title: {trial_info['title']}")
    if trial_info.get("conditions"):
        parts.append(f"\nConditions: {', '.join(trial_info['conditions'])}")
    return "\n".join(parts)


async def fmt_deliverable_context(deliverable_id: int, db_session: AsyncSession) -> str:
    """Format deliverable-specific context entries for agent context."""
    deliverable_info = await get_deliverable_context(db_session, deliverable_id)
    if not deliverable_info:
        return ""
    parts = ["=== DELIVERABLE CONTEXT ==="]
    for ctx in deliverable_info:
        parts.append(f"\n[{ctx['type'].upper()}]")
        parts.append(ctx["content"])
    return "\n".join(parts)


async def fmt_section_context(section_id: int, db_session: AsyncSession) -> str:
    """Format section-specific context entries for agent context."""
    section_info = await get_section_context(db_session, section_id)
    if not section_info:
        return ""
    parts = ["=== SECTION SPECIFIC INSTRUCTIONS ==="]
    for info in section_info:
        parts.append(f"\n[{info['type'].upper()}]")
        parts.append(info["content"])
    return "\n".join(parts)
