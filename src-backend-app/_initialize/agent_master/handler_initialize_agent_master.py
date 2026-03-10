import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._agent.agent import AgentMaster, AgentModelList
from common.sqlalchemy_models.my_trials._agent.enum import AgentType
from sqlalchemy import select, func
from sqlalchemy.dialects.postgresql import insert
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeAgentMasterForm(BaseModel):
    """Request model for initializing agent masters"""
    pass


class AgentMasterInitResponse(BaseModel):
    """Response model for agent master initialization"""
    agents_created: int
    message: str
    details: List[Dict[str, Any]]


def load_agent_prompt_from_file(agent_type: str, base_dir: Path) -> str | None:
    """
    Load agent system prompt from text file.
    Checks multiple directories: protocol/, csr/, kb_research_agent/
    
    Args:
        agent_type: The agent type (e.g., 'objectives_endpoints', 'csr_synopsis', 'kb_research_agent')
        base_dir: Base directory where prompt folders are located
    
    Returns:
        Prompt text if file exists, None otherwise
    """
    # Check all possible directories
    directories = ["protocol", "csr", "kb_research_agent", "generate", "_common"]
    
    for dir_name in directories:
        prompt_dir = base_dir / dir_name
        prompt_file = prompt_dir / f"{agent_type}.txt"
        
        if prompt_file.exists():
            try:
                prompt_text = prompt_file.read_text(encoding='utf-8')
                logger.info(f"Loaded prompt from {prompt_file} for agent '{agent_type}'")
                return prompt_text
            except Exception as e:
                logger.warning(f"Failed to read prompt file {prompt_file}: {str(e)}")
                continue
    
    logger.debug(f"No prompt file found for agent '{agent_type}' in any directory")
    return None


async def load_agent_master_config() -> Dict[str, Any]:
    """Load agent master configuration from JSON files (protocol, CSR, and general)"""
    try:
        # Get the directory where this handler file is located
        current_dir = Path(__file__).parent
        
        # Load protocol agents
        protocol_config_file = current_dir / "agent_master_init_protocol.json"
        with open(protocol_config_file, 'r', encoding='utf-8') as f:
            protocol_config = json.load(f)
        logger.info(f"Loaded protocol agent configuration from {protocol_config_file}")
        
        # Load CSR agents
        csr_config_file = current_dir / "agent_master_init_csr.json"
        with open(csr_config_file, 'r', encoding='utf-8') as f:
            csr_config = json.load(f)
        logger.info(f"Loaded CSR agent configuration from {csr_config_file}")
        
        # Load knowledge base agents
        kb_config_file = current_dir / "agent_master_init_kb_research_agent.json"
        with open(kb_config_file, 'r', encoding='utf-8') as f:
            kb_config = json.load(f)
        logger.info(f"Loaded KB research agent configuration from {kb_config_file}")

        # Load generate pipeline agents
        generate_config_file = current_dir / "agent_master_init_generate.json"
        with open(generate_config_file, 'r', encoding='utf-8') as f:
            generate_config = json.load(f)
        logger.info(f"Loaded generate pipeline agent configuration from {generate_config_file}")
        
        # Load common agents (conversation_summary, etc.)
        common_config_file = current_dir / "agent_master_init_common.json"
        with open(common_config_file, 'r', encoding='utf-8') as f:
            common_config = json.load(f)
        logger.info(f"Loaded common agent configuration from {common_config_file}")
        
        # Combine all configurations
        combined_config = {
            "agent_masters": (
                protocol_config.get("agent_masters", []) + 
                csr_config.get("agent_masters", []) + 
                kb_config.get("agent_masters", []) +
                generate_config.get("agent_masters", []) +
                common_config.get("agent_masters", [])
            )
        }
        
        # Load prompts from text files and override JSON prompts where available
        prompts_loaded = 0
        for agent_config in combined_config["agent_masters"]:
            agent_type = agent_config.get("agent_type")
            if agent_type:
                prompt_from_file = load_agent_prompt_from_file(agent_type, current_dir)
                if prompt_from_file:
                    agent_config["default_system_prompt"] = prompt_from_file
                    prompts_loaded += 1
        
        logger.info(f"Combined {len(protocol_config.get('agent_masters', []))} protocol agents, "
                   f"{len(csr_config.get('agent_masters', []))} CSR agents, "
                   f"{len(kb_config.get('agent_masters', []))} KB research agents, "
                   f"{len(generate_config.get('agent_masters', []))} generate pipeline agents, and "
                   f"{len(common_config.get('agent_masters', []))} common agents")
        logger.info(f"Loaded {prompts_loaded} agent prompts from text files (protocol/, csr/, kb_research_agent/, generate/, _common/)")
        return combined_config
    
    except FileNotFoundError as e:
        logger.error(f"Agent master configuration file not found: {str(e)}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in agent master configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading agent master configuration: {str(e)}")
        raise



async def get_model_lookup_dict(db: DBSession) -> Dict[tuple, Dict[str, Any]]:
    """
    Fetch all models from AgentModelList and create a lookup dictionary.
    Key: (model_name_lower, model_provider_lower)
    Value: dict with model_id and max_tokens
    """
    query = select(AgentModelList)
    result = await db.execute(query)
    models = result.scalars().all()
    
    # Create lookup dictionary with case-insensitive keys
    model_lookup = {
        (model.model_name.lower(), model.model_provider.lower()): {
            "id": model.id,
            "max_tokens": model.max_tokens
        }
        for model in models
    }
    
    logger.info(f"Loaded {len(model_lookup)} models into lookup dictionary")
    return model_lookup


async def create_agent_from_config(
    db: DBSession, 
    agent_config: Dict[str, Any],
    model_lookup: Dict[tuple, Dict[str, Any]]
) -> Dict[str, Any]:
    """Create an agent master from configuration"""
    
    agent_type_str = agent_config["agent_type"]
    agent_name = agent_config["agent_name"]
    default_model_name = agent_config.get("default_model_name")
    default_model_provider = agent_config.get("default_model_provider")
    
    # Validate agent_type enum
    try:
        agent_type_enum = AgentType(agent_type_str)
    except ValueError:
        raise ValueError(f"Invalid agent_type: {agent_type_str}")
    
    # Look up default_model_id and max_tokens if model name and provider are provided
    default_model_id = None
    default_max_tokens = agent_config.get("default_max_tokens", 100000)  # fallback default
    
    if default_model_name and default_model_provider:
        lookup_key = (default_model_name.lower(), default_model_provider.lower())
        model_info = model_lookup.get(lookup_key)
        
        if model_info is None:
            error_msg = (
                f"Model not found for agent '{agent_name}': "
                f"model_name='{default_model_name}', model_provider='{default_model_provider}'. "
                f"Please ensure the model exists in AgentModelList table."
            )
            logger.error(error_msg)
            raise ValueError(error_msg)
        
        default_model_id = model_info["id"]
        default_max_tokens = model_info["max_tokens"] or default_max_tokens  # use model's max_tokens if available
        
        logger.info(
            f"Found model ID {default_model_id} with max_tokens={default_max_tokens} "
            f"for '{default_model_name}' from '{default_model_provider}' for agent '{agent_name}'"
        )
    
    # Create new agent master
    new_agent_dict = {
        "agent_type": agent_type_enum,
        "agent_name": agent_config["agent_name"],
        "agent_description": agent_config.get("agent_description"),
        "default_system_prompt": agent_config.get("default_system_prompt"),
        "default_model_id": default_model_id,
        "default_temperature": agent_config.get("default_temperature", 0.0),
        "default_max_tokens": default_max_tokens,
        "is_active": agent_config.get("is_active", True),
        "agent_config": agent_config.get("agent_config", {})
    }

    insert_stmt = insert(AgentMaster).values(new_agent_dict).on_conflict_do_update(
        index_elements=['agent_name'],
        set_=new_agent_dict
    )
    await db.execute(insert_stmt)
    await db.flush()  # Flush to get the ID

    logger.info(f"Upserted agent master '{agent_name}' ({agent_type_str}) with model_id={default_model_id}, max_tokens={default_max_tokens}")
    
    return {
        "agent_name": agent_name,
        "agent_type": agent_type_str,
        "default_model_id": default_model_id,
        "default_model_name": default_model_name,
        "default_model_provider": default_model_provider,
        "default_max_tokens": default_max_tokens
    }


async def handler(form: InitializeAgentMasterForm, db: DBSession):
    """Main handler for initializing agent masters"""
    try:
        # Load configuration
        config_data = await load_agent_master_config()
        
        # Load all models into lookup dictionary (single query)
        model_lookup = await get_model_lookup_dict(db)
        
        agents_created = 0
        agents_skipped = 0
        details = []
        
        # Process each agent master
        agent_masters = config_data.get("agent_masters", [])
        
        for agent_config in agent_masters:
            try:
                result = await create_agent_from_config(db, agent_config, model_lookup)
                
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
        else:
            message = "No agent masters were processed"
        
        response = AgentMasterInitResponse(
            agents_created=agents_created,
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
    result = test_handler(handler, request, stage='dev',db='t')
    print("=== Initialize Agent Masters ===")
    print(result)