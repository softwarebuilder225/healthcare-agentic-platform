import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.agent import AgentMaster
from common.sqlalchemy_models.protocol.enum import AgentType
from sqlalchemy import select, func

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeAgentMasterForm(BaseModel):
    """Request model for initializing agent masters"""
    pass


class AgentMasterInitResponse(BaseModel):
    """Response model for agent master initialization"""
    agents_created: int
    agents_skipped: int
    message: str
    details: List[Dict[str, Any]]


async def load_agent_master_config() -> Dict[str, Any]:
    """Load agent master configuration from JSON file"""
    try:
        # Get the directory where this handler file is located
        current_dir = Path(__file__).parent
        config_file = current_dir / "agent_master_init.json"
        
        with open(config_file, 'r') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded agent master configuration from {config_file}")
        return config_data
    
    except FileNotFoundError:
        logger.error(f"Agent master configuration file not found: {config_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in agent master configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading agent master configuration: {str(e)}")
        raise


async def check_agent_exists(db: DBSession, agent_type: str) -> bool:
    """Check if an agent master already exists for the given agent type"""
    query = select(AgentMaster).where(
        AgentMaster.agent_type == agent_type
    )
    result = await db.execute(query)
    existing_agent = result.scalar_one_or_none()
    return existing_agent is not None


async def create_agent_from_config(
    db: DBSession, 
    agent_config: Dict[str, Any]
) -> Dict[str, Any]:
    """Create an agent master from configuration"""
    
    agent_type_str = agent_config["agent_type"]
    agent_name = agent_config["agent_name"]
    
    # Validate agent_type enum
    try:
        agent_type_enum = AgentType(agent_type_str)
    except ValueError:
        raise ValueError(f"Invalid agent_type: {agent_type_str}")
    
    # Check if agent already exists
    agent_exists = await check_agent_exists(db, agent_type_enum)
    
    if agent_exists:
        logger.info(f"Agent '{agent_name}' ({agent_type_str}) already exists, skipping")
        return {
            "name": agent_name,
            "type": agent_type_str,
            "action": "skipped",
            "reason": "already_exists"
        }
    
    # Create new agent master
    new_agent = AgentMaster(
        agent_type=agent_type_enum,
        agent_name=agent_config["agent_name"],
        agent_description=agent_config.get("agent_description"),
        default_system_prompt=agent_config.get("default_system_prompt"),
        default_model_id=None,  # Will be set later when models are created
        default_temperature=agent_config.get("default_temperature", 0.0),
        default_max_tokens=agent_config.get("default_max_tokens", 100000),
        is_active=agent_config.get("is_active", True),
        agent_config=agent_config.get("agent_config", {})
    )
    
    db.add(new_agent)
    await db.flush()  # Flush to get the ID
    
    logger.info(f"Created agent master '{agent_name}' ({agent_type_str})")
    
    return {
        "name": agent_name,
        "type": agent_type_str,
        "action": "created",
        "agent_id": new_agent.id
    }


async def handler(form: InitializeAgentMasterForm, db: DBSession):
    """Main handler for initializing agent masters"""
    try:
        # Load configuration
        config_data = await load_agent_master_config()
        
        agents_created = 0
        agents_skipped = 0
        details = []
        
        # Process each agent master
        agent_masters = config_data.get("agent_masters", [])
        
        for agent_config in agent_masters:
            try:
                result = await create_agent_from_config(db, agent_config)
                
                if result["action"] == "skipped":
                    agents_skipped += 1
                else:
                    agents_created += 1
                
                details.append(result)
                
            except Exception as e:
                logger.error(f"Error creating agent '{agent_config.get('agent_name', 'unknown')}': {str(e)}")
                details.append({
                    "name": agent_config.get("agent_name", "unknown"),
                    "type": agent_config.get("agent_type", "unknown"),
                    "action": "failed",
                    "error": str(e)
                })
        
        # Commit all changes
        await db.commit()
        
        # Prepare response
        if agents_created > 0:
            message = f"Successfully initialized {agents_created} agent master(s)"
            if agents_skipped > 0:
                message += f" ({agents_skipped} skipped as they already exist)"
        elif agents_skipped > 0:
            message = f"All {agents_skipped} agent master(s) already exist"
        else:
            message = "No agent masters were processed"
        
        response = AgentMasterInitResponse(
            agents_created=agents_created,
            agents_skipped=agents_skipped,
            message=message,
            details=details
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error initializing agent masters: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing agent masters: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test initialization
    request = InitializeAgentMasterForm()
    result = test_handler(handler, request, stage='dev')
    print("=== Initialize Agent Masters ===")
    print(result)