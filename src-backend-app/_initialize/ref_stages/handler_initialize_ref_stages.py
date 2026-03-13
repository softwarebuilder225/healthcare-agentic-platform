"""
Handler: Initialize Reference Stages
Initialize reference stage definitions from JSON configuration
"""

import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.reference_tables import RefStages
from common.sqlalchemy_models.my_trials._main.enum import WorkflowStageType, WorkflowType
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import select

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeRefStagesForm(BaseModel):
    """Request model for initializing reference stages"""
    pass


async def load_ref_stages_config() -> Dict[str, Any]:
    """Load reference stages configuration from JSON file"""
    try:
        current_dir = Path(__file__).parent
        config_file = current_dir / "ref_stages_init.json"
        
        with open(config_file, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded reference stages configuration from {config_file}")
        return config_data
    
    except FileNotFoundError:
        logger.error(f"Reference stages configuration file not found: {config_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in reference stages configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading reference stages configuration: {str(e)}")
        raise


async def handler(form: InitializeRefStagesForm, db: DBSession):
    """Initialize reference stages from configuration"""
    try:
        # Load configuration
        config_data = await load_ref_stages_config()
        
        stages_created = 0
        details = []
        
        # Process each reference stage
        reference_stages = config_data.get("reference_stages", [])
        
        for stage_config in reference_stages:
            try:
                workflow_id = stage_config["workflow_id"]
                stage_name = stage_config["stage_name"]
                stage_type_str = stage_config["stage_type"]
                workflow_type_str = stage_config["workflow_type"]

                # Validate enums
                try:
                    stage_type_enum = WorkflowStageType(stage_type_str)
                except ValueError as e:
                    raise ValueError(f"Invalid stage_type: {str(e)}")

                try:
                    workflow_type_enum = WorkflowType(workflow_type_str)
                except ValueError as e:
                    raise ValueError(f"Invalid workflow_type: {str(e)}")
                
                # Create stage dict
                new_stage_dict = {
                    "workflow_id": workflow_id,
                    "stage_type": stage_type_enum,
                    "workflow_type": workflow_type_enum,
                    "sequence_order": stage_config["sequence_order"],
                    "stage_name": stage_name,
                    "description": stage_config.get("description"),
                    "is_editable": stage_config.get("is_editable", False),
                    "min_approvers": stage_config.get("min_approvers", 1),
                    "max_approvers": stage_config.get("max_approvers", 1),
                    "workflow_actions": stage_config.get("workflow_actions", {})
                }

                # Upsert: insert or update on conflict
                insert_stmt = insert(RefStages).values(new_stage_dict).on_conflict_do_update(
                    index_elements=['workflow_id', 'stage_type'],
                    set_=new_stage_dict
                )
                await db.execute(insert_stmt)
                await db.flush()

                logger.info(f"Upserted reference stage '{stage_name}' (workflow_id={workflow_id}, stage_type={stage_type_str})")
                
                stages_created += 1
                details.append({
                    "workflow_id": workflow_id,
                    "stage_type": stage_type_str,
                    "stage_name": stage_name,
                    "sequence_order": stage_config["sequence_order"]
                })
                
            except Exception as e:
                logger.error(f"Error creating stage '{stage_config.get('stage_name', 'unknown')}': {str(e)}")
                details.append({
                    "stage_name": stage_config.get("stage_name", "unknown"),
                    "workflow_id": stage_config.get("workflow_id", "unknown"),
                    "stage_type": stage_config.get("stage_type", "unknown"),
                    "action": "failed",
                    "error": str(e)
                })
        
        # Commit all changes
        await db.commit()
        
        # Query and log sorted data
        result = await db.execute(
            select(RefStages).order_by(RefStages.sequence_order, RefStages.stage_type)
        )
        sorted_stages = result.scalars().all()
        logger.info("=== Sorted Reference Stages ===")
        for stage in sorted_stages:
            logger.info(f"  {stage.sequence_order}: workflow_id={stage.workflow_id} - {stage.stage_name} ({stage.stage_type})")
        
        # Determine status based on results
        total_stages = len(reference_stages)
        failed_count = sum(1 for d in details if d.get("action") == "failed")
        
        if stages_created == 0 and failed_count > 0:
            # All failed
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Failed to initialize any reference stages. All {total_stages} stage(s) failed.",
                data={
                    "stages_created": stages_created,
                    "details": details
                }
            )
        elif stages_created > 0 and failed_count > 0:
            # Partial success
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message=f"Partially initialized reference stages: {stages_created} succeeded, {failed_count} failed out of {total_stages} total",
                data={
                    "stages_created": stages_created,
                    "details": details
                }
            )
        else:
            # All succeeded
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message=f"Successfully initialized {stages_created} reference stage(s)",
                data={
                    "stages_created": stages_created,
                    "details": details
                }
            )
        
    except Exception as e:
        logger.error(f"Error initializing reference stages: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing reference stages: {str(e)}",
            data=None
        )


# Test function
async def test_initialize_ref_stages(db: DBSession):
    """Test reference stages initialization"""
    form = InitializeRefStagesForm()
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = InitializeRefStagesForm()
    result = test_handler(handler, request, stage='dev', db='t')
    print("=== Initialize Reference Stages ===")
    print(result)
