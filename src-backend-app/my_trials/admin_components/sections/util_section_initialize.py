"""
Utilities for Section Initialization
Handles agent configuration and other initialization tasks for newly created sections
"""

from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import logging

from common.sqlalchemy_models.my_trials._agent.agent import AgentMaster, SectionAgentSettings
from common.sqlalchemy_models.my_trials._agent.enum import AgentType

logger = logging.getLogger(__name__)


# ============================================================================
# AGENT CONFIGURATION SYSTEM
# ============================================================================

async def get_agent_master(db: AsyncSession, agent_type: AgentType) -> Optional[AgentMaster]:
    """
    Get active agent master by type
    
    Args:
        db: Database session
        agent_type: Type of agent to retrieve
        
    Returns:
        AgentMaster object if found and active, None otherwise
    """
    query = select(AgentMaster).where(
        AgentMaster.agent_type == agent_type,
        AgentMaster.is_active == True
    )
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def create_section_agent_settings(
    db: AsyncSession,
    deliverable_id: int,
    section_id: int,
    agent_assignments: List[Dict[str, Any]]
) -> List[SectionAgentSettings]:
    """
    Create agent settings for a section based on assignments.
    Copies default settings from AgentMaster templates.
    
    This function:
    1. Looks up each agent type in AgentMaster
    2. Copies default configuration (prompts, model settings)
    3. Creates SectionAgentSettings entries linking agents to the section
    
    Args:
        db: Database session
        deliverable_id: Deliverable ID
        section_id: Section ID
        agent_assignments: List of agent assignment configurations
            Example: [
                {
                    "agent_type": "protocol_section_agent",
                    "instance_description": "Main protocol writing agent",
                    "additional_config": {"custom_key": "value"}
                }
            ]
    
    Returns:
        List of created SectionAgentSettings objects
        
    Example:
        agent_assignments = [
            {
                "agent_type": "protocol_section_agent",
                "instance_description": "Objectives section agent"
            },
            {
                "agent_type": "knowledge_base_agent",
                "instance_description": "KB assistant for research",
                "additional_config": {"search_depth": "comprehensive"}
            }
        ]
        
        settings = await create_section_agent_settings(
            db=db,
            deliverable_id=1,
            section_id=10,
            agent_assignments=agent_assignments
        )
    """
    created_settings = []
    
    for assignment in agent_assignments:
        agent_type_str = assignment.get("agent_type")
        if not agent_type_str:
            logger.warning("Agent assignment missing 'agent_type', skipping")
            continue
        
        # Convert string to enum
        try:
            agent_type_enum = AgentType(agent_type_str)
        except ValueError:
            logger.warning(f"Invalid agent type: {agent_type_str}, skipping")
            continue
        
        # Get agent master template
        agent_master = await get_agent_master(db, agent_type_enum)
        if not agent_master:
            logger.warning(f"No active agent master found for type: {agent_type_str}, skipping")
            continue
        
        # Build instance configuration
        instance_config = {
            "agent_type": agent_type_str
        }
        
        # Merge any additional config provided
        additional_config = assignment.get("additional_config", {})
        instance_config.update(additional_config)
        
        # Create agent settings by copying from template
        agent_settings = SectionAgentSettings(
            deliverable_id=deliverable_id,
            section_id=section_id,
            agent_master_id=agent_master.id,
            instance_description=agent_master.agent_description,  # Use description from agent_master
            
            # Copy defaults from AgentMaster template
            system_prompt=agent_master.default_system_prompt,
            model_id=agent_master.default_model_id,
            max_tokens=agent_master.default_max_tokens,
            temperature=agent_master.default_temperature,
            
            # Store instance-specific configuration
            instance_config=instance_config
        )
        
        db.add(agent_settings)
        created_settings.append(agent_settings)
        
        logger.info(
            f"Created agent settings for section {section_id}: "
            f"{agent_type_str} (master_id={agent_master.id})"
        )
    
    return created_settings


async def initialize_section_agents(
    db: AsyncSession,
    deliverable_id: int,
    section_id: int,
    agent_assignments: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    High-level function to initialize all agents for a section.
    
    This is the main entry point for agent configuration during section creation.
    
    Args:
        db: Database session
        deliverable_id: Deliverable ID
        section_id: Section ID
        agent_assignments: List of agent configurations
        
    Returns:
        Dict with summary of agent initialization:
            {
                "agents_created": int,
                "agent_types": List[str],
                "details": List[Dict]
            }
    
    Example:
        result = await initialize_section_agents(
            db=db,
            deliverable_id=1,
            section_id=10,
            agent_assignments=[
                {
                    "agent_type": "protocol_section_agent",
                    "instance_description": "Main content writer"
                }
            ]
        )
        # Returns: {"agents_created": 1, "agent_types": ["protocol_section_agent"], ...}
    """
    try:
        # Create agent settings
        created_settings = await create_section_agent_settings(
            db=db,
            deliverable_id=deliverable_id,
            section_id=section_id,
            agent_assignments=agent_assignments
        )
        
        # Build response
        agent_types = []
        details = []
        for settings in created_settings:
            agent_types.append(settings.instance_config.get("agent_type", "unknown"))
            details.append({
                "agent_type": settings.instance_config.get("agent_type"),
                "agent_master_id": settings.agent_master_id,
                "description": settings.instance_description,
                "model_id": settings.model_id
            })
        
        return {
            "agents_created": len(created_settings),
            "agent_types": agent_types,
            "details": details
        }
        
    except Exception as e:
        logger.error(f"Error initializing section agents: {str(e)}")
        raise


# ============================================================================
# USAGE EXAMPLE
# ============================================================================

if __name__ == "__main__":
    """
    Example usage of agent configuration system:
    
    # After creating a section, initialize its agents:
    
    from my_trials.admin_components.sections.util_section_initialize import initialize_section_agents
    
    # Define which agents this section needs
    agent_config = [
        {
            "agent_type": "protocol_section_agent",
            "instance_description": "Primary content generation agent for Objectives section",
            "additional_config": {
                "focus_area": "objectives_and_endpoints",
                "writing_style": "concise"
            }
        },
        {
            "agent_type": "knowledge_base_agent",
            "instance_description": "Research assistant for finding relevant guidelines",
            "additional_config": {
                "search_depth": "comprehensive"
            }
        }
    ]
    
    # Initialize agents for the section
    result = await initialize_section_agents(
        db=db,
        deliverable_id=1,
        section_id=10,
        agent_assignments=agent_config
    )
    
    print(f"Initialized {result['agents_created']} agents")
    print(f"Agent types: {', '.join(result['agent_types'])}")
    """
    pass
