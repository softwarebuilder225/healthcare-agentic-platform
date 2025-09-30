import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.agent import AgentModelList
from sqlalchemy import select, func

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeAgentModelsForm(BaseModel):
    """Request model for initializing agent models"""
    pass


class AgentModelsInitResponse(BaseModel):
    """Response model for agent models initialization"""
    models_created: int
    models_skipped: int
    message: str
    details: List[Dict[str, Any]]


async def load_agent_models_config() -> Dict[str, Any]:
    """Load agent models configuration from JSON file"""
    try:
        # Get the directory where this handler file is located
        current_dir = Path(__file__).parent
        config_file = current_dir / "agent_models_init.json"
        
        with open(config_file, 'r') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded agent models configuration from {config_file}")
        return config_data
    
    except FileNotFoundError:
        logger.error(f"Agent models configuration file not found: {config_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in agent models configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading agent models configuration: {str(e)}")
        raise


async def check_model_exists(db: DBSession, model_name: str, model_provider: str) -> bool:
    """Check if an agent model already exists (case-insensitive name and provider check)"""
    query = select(AgentModelList).where(
        func.lower(AgentModelList.model_name) == func.lower(model_name),
        func.lower(AgentModelList.model_provider) == func.lower(model_provider)
    )
    result = await db.execute(query)
    existing_model = result.scalar_one_or_none()
    return existing_model is not None


async def create_model_from_config(
    db: DBSession, 
    model_config: Dict[str, Any]
) -> Dict[str, Any]:
    """Create an agent model from configuration"""
    
    model_name = model_config["model_name"]
    model_provider = model_config["model_provider"]
    
    # Check if model already exists
    model_exists = await check_model_exists(db, model_name, model_provider)
    
    if model_exists:
        logger.info(f"Model '{model_name}' from '{model_provider}' already exists, skipping")
        return {
            "name": model_name,
            "provider": model_provider,
            "action": "skipped",
            "reason": "already_exists"
        }
    
    # Create new agent model
    new_model = AgentModelList(
        model_name=model_config["model_name"],
        model_provider=model_config["model_provider"],
        model_path=model_config["model_path"],
        max_tokens=model_config.get("max_tokens"),
        supports_tools=model_config.get("supports_tools", True),
        supports_streaming=model_config.get("supports_streaming", True),
        cost_per_input_token=model_config.get("cost_per_input_token"),
        cost_per_output_token=model_config.get("cost_per_output_token"),
        is_active=model_config.get("is_active", True),
        config=model_config.get("config", {})
    )
    
    db.add(new_model)
    await db.flush()  # Flush to get the ID
    
    logger.info(f"Created agent model '{model_name}' from '{model_provider}'")
    
    return {
        "name": model_name,
        "provider": model_provider,
        "action": "created",
        "model_id": new_model.id
    }


async def handler(form: InitializeAgentModelsForm, db: DBSession):
    """Main handler for initializing agent models"""
    try:
        # Load configuration
        config_data = await load_agent_models_config()
        
        models_created = 0
        models_skipped = 0
        details = []
        
        # Process each agent model
        agent_models = config_data.get("agent_models", [])
        
        for model_config in agent_models:
            try:
                result = await create_model_from_config(db, model_config)
                
                if result["action"] == "skipped":
                    models_skipped += 1
                else:
                    models_created += 1
                
                details.append(result)
                
            except Exception as e:
                logger.error(f"Error creating model '{model_config.get('model_name', 'unknown')}': {str(e)}")
                details.append({
                    "name": model_config.get("model_name", "unknown"),
                    "provider": model_config.get("model_provider", "unknown"),
                    "action": "failed",
                    "error": str(e)
                })
        
        # Commit all changes
        await db.commit()
        
        # Prepare response
        if models_created > 0:
            message = f"Successfully initialized {models_created} agent model(s)"
            if models_skipped > 0:
                message += f" ({models_skipped} skipped as they already exist)"
        elif models_skipped > 0:
            message = f"All {models_skipped} agent model(s) already exist"
        else:
            message = "No agent models were processed"
        
        response = AgentModelsInitResponse(
            models_created=models_created,
            models_skipped=models_skipped,
            message=message,
            details=details
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error initializing agent models: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing agent models: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test initialization
    request = InitializeAgentModelsForm()
    result = test_handler(handler, request, stage='dev')
    print("=== Initialize Agent Models ===")
    print(result)