"""
Utilities for Section / Deliverable Initialization
Handles agent assignment for newly created deliverables.

New architecture: one orchestrator is assigned per deliverable via DeliverableAgentAssignment.
The default orchestrator comes from DeliverableAgentDefault (seeded by deliverable_type).
Per-section agent settings (SectionAgentSettings) no longer exist.
"""

from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import logging

from common.sqlalchemy_models.my_trials._agent.agent import DeliverableAgentDefault, DeliverableAgentAssignment

logger = logging.getLogger(__name__)


# ============================================================================
# AGENT ASSIGNMENT
# ============================================================================

async def initialize_deliverable_agent(
    db: AsyncSession,
    deliverable_id: int,
    deliverable_type: str,
) -> Dict[str, Any]:
    """
    Assign the default orchestrator agent to a newly created deliverable.

    Looks up DeliverableAgentDefault for the given deliverable_type and creates
    a DeliverableAgentAssignment row.  If no default is configured the deliverable
    is left without an assignment (not an error — one can be assigned later).

    Returns:
        {"agents_created": int, "agent_id": str | None}
    """
    result = await db.execute(
        select(DeliverableAgentDefault).where(
            DeliverableAgentDefault.deliverable_type == deliverable_type
        )
    )
    default = result.scalar_one_or_none()

    if not default:
        logger.info(
            f"No default agent configured for deliverable_type='{deliverable_type}', skipping assignment"
        )
        return {"agents_created": 0, "agent_id": None}

    assignment = DeliverableAgentAssignment(
        deliverable_id=deliverable_id,
        agent_id=default.agent_id,
    )
    db.add(assignment)

    logger.info(
        f"Assigned agent '{default.agent_id}' to deliverable {deliverable_id} "
        f"(type='{deliverable_type}')"
    )
    return {"agents_created": 1, "agent_id": default.agent_id}

