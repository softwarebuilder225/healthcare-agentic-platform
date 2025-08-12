import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.approval import (
    WorkflowDefinition, WorkflowStage
)
from common.sqlalchemy_models.protocol.enum import (
    WorkflowType, WorkflowStageType
)
from sqlalchemy import select, func

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeProtocolForm(BaseModel):
    """Request model for initializing protocol workflows"""
    pass


class WorkflowInitResponse(BaseModel):
    """Response model for workflow initialization"""
    workflows_created: int
    stages_created: int
    workflows_skipped: int
    message: str
    details: List[Dict[str, Any]]


async def load_workflow_config() -> Dict[str, Any]:
    """Load workflow configuration from JSON file"""
    try:
        # Get the directory where this handler file is located
        current_dir = Path(__file__).parent
        config_file = current_dir / "workflow_init.json"
        
        with open(config_file, 'r') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded workflow configuration from {config_file}")
        return config_data
    
    except FileNotFoundError:
        logger.error(f"Workflow configuration file not found: {config_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in workflow configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading workflow configuration: {str(e)}")
        raise


async def check_workflow_exists(db: DBSession, name: str, workflow_type: str) -> bool:
    """Check if a workflow definition already exists (case-insensitive name check)"""
    query = select(WorkflowDefinition).where(
        func.lower(WorkflowDefinition.name) == func.lower(name),
        WorkflowDefinition.workflow_type == workflow_type
    )
    result = await db.execute(query)
    existing_workflow = result.scalar_one_or_none()
    return existing_workflow is not None


async def create_workflow_from_config(
    db: DBSession, 
    workflow_config: Dict[str, Any]
) -> Dict[str, Any]:
    """Create a workflow definition and its stages from configuration"""
    
    workflow_name = workflow_config["name"]
    workflow_type_str = workflow_config["workflow_type"]
    
    # Check if workflow already exists
    workflow_exists = await check_workflow_exists(db, workflow_name, workflow_type_str)
    
    if workflow_exists:
        logger.info(f"Workflow '{workflow_name}' already exists, skipping")
        return {
            "name": workflow_name,
            "action": "skipped",
            "reason": "already_exists",
            "stages_created": 0
        }
    
    # Convert string enum to enum value
    try:
        workflow_type_enum = WorkflowType(workflow_type_str)
    except ValueError:
        raise ValueError(f"Invalid workflow_type: {workflow_type_str}")
    
    # Create new workflow definition
    new_workflow = WorkflowDefinition(
        name=workflow_config["name"],
        description=workflow_config.get("description"),
        workflow_type=workflow_type_enum,
        is_active=workflow_config.get("is_active", True),
        is_default=workflow_config.get("is_default", False),
        stages_config=workflow_config.get("stages_config", {})
    )
    
    db.add(new_workflow)
    await db.flush()  # Flush to get the ID
    
    # Create stages
    stages_created = 0
    stages_config = workflow_config.get("stages", [])
    
    for stage_config in stages_config:
        try:
            stage_type_enum = WorkflowStageType(stage_config["stage_type"])
        except ValueError:
            raise ValueError(f"Invalid stage_type: {stage_config['stage_type']}")
        
        new_stage = WorkflowStage(
            workflow_definition_id=new_workflow.id,
            stage_name=stage_config["stage_name"],
            stage_type=stage_type_enum,
            stage_order=stage_config["stage_order"],
            description=stage_config.get("description"),
            is_required=stage_config.get("is_required", True),
            can_skip=stage_config.get("can_skip", False),
            min_approvers=stage_config.get("min_approvers", 1),
            max_approvers=stage_config.get("max_approvers", 1)
        )
        
        db.add(new_stage)
        stages_created += 1
    
    logger.info(f"Created workflow '{workflow_name}' with {stages_created} stages")
    
    return {
        "name": workflow_name,
        "action": "created",
        "workflow_id": new_workflow.id,
        "stages_created": stages_created
    }


async def handler(form: InitializeProtocolForm, db: DBSession):
    """Main handler for initializing protocol workflows"""
    try:
        # Load configuration
        config_data = await load_workflow_config()
        
        workflows_created = 0
        workflows_skipped = 0
        total_stages_created = 0
        details = []
        
        # Process each workflow definition
        workflow_definitions = config_data.get("workflow_definitions", [])
        
        for workflow_config in workflow_definitions:
            try:
                result = await create_workflow_from_config(db, workflow_config)
                
                if result["action"] == "skipped":
                    workflows_skipped += 1
                else:
                    workflows_created += 1
                
                total_stages_created += result["stages_created"]
                details.append(result)
                
            except Exception as e:
                logger.error(f"Error creating workflow '{workflow_config.get('name', 'unknown')}': {str(e)}")
                details.append({
                    "name": workflow_config.get("name", "unknown"),
                    "action": "failed",
                    "error": str(e),
                    "stages_created": 0
                })
        
        # Commit all changes
        await db.commit()
        
        # Prepare response
        if workflows_created > 0:
            message = f"Successfully initialized {workflows_created} workflow(s) with {total_stages_created} total stages"
            if workflows_skipped > 0:
                message += f" ({workflows_skipped} skipped as they already exist)"
        elif workflows_skipped > 0:
            message = f"All {workflows_skipped} workflow(s) already exist"
        else:
            message = "No workflows were processed"
        
        response = WorkflowInitResponse(
            workflows_created=workflows_created,
            stages_created=total_stages_created,
            workflows_skipped=workflows_skipped,
            message=message,
            details=details
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error initializing protocol workflows: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing protocol workflows: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test initialization
    request = InitializeProtocolForm()
    result = test_handler(handler, request, stage='dev')
    print("=== Initialize workflows ===")
    print(result)