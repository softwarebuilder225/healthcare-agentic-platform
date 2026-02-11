import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.reference_tables import RefDeliverables
from common.sqlalchemy_models.my_trials._main.enum import DeliverableType
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeRefDeliverablesForm(BaseModel):
    """Request model for initializing reference deliverables"""
    pass


class RefDeliverablesInitResponse(BaseModel):
    """Response model for reference deliverables initialization"""
    deliverables_created: int
    message: str
    details: List[Dict[str, Any]]


async def load_ref_deliverables_config() -> Dict[str, Any]:
    """Load reference deliverables configuration from JSON file"""
    try:
        # Get the directory where this handler file is located
        current_dir = Path(__file__).parent
        config_file = current_dir / "ref_deliverables_init.json"
        
        with open(config_file, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded reference deliverables configuration from {config_file}")
        return config_data
    
    except FileNotFoundError:
        logger.error(f"Reference deliverables configuration file not found: {config_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in reference deliverables configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading reference deliverables configuration: {str(e)}")
        raise


async def create_deliverable_from_config(
    db: DBSession, 
    deliverable_config: Dict[str, Any]
) -> Dict[str, Any]:
    """Create a reference deliverable from configuration"""
    
    deliverable_uq_id_str = deliverable_config["deliverable_uq_id"]
    deliverable_name = deliverable_config["deliverable_name"]
    
    # Validate deliverable_uq_id enum
    try:
        deliverable_type_enum = DeliverableType(deliverable_uq_id_str)
    except ValueError:
        raise ValueError(f"Invalid deliverable_uq_id: {deliverable_uq_id_str}")
    
    # Create new reference deliverable
    new_deliverable_dict = {
        "deliverable_uq_id": deliverable_type_enum,
        "name": deliverable_name,
        "description": deliverable_config.get("description"),
        "stage": deliverable_config.get("regulatory_stage"),
        "category": deliverable_config.get("category"),
        "display_order": deliverable_config.get("order"),
        "notes": None,  
        "tags": []
    }

    # Upsert: insert or update on conflict
    insert_stmt = insert(RefDeliverables).values(new_deliverable_dict).on_conflict_do_update(
        index_elements=['deliverable_uq_id'],
        set_=new_deliverable_dict
    )
    await db.execute(insert_stmt)
    await db.flush()

    logger.info(f"Upserted reference deliverable '{deliverable_name}' ({deliverable_uq_id_str})")
    
    return {
        "deliverable_uq_id": deliverable_uq_id_str,
        "deliverable_name": deliverable_name,
        "regulatory_stage": deliverable_config.get("regulatory_stage"),
        "category": deliverable_config.get("category")
    }


async def handler(form: InitializeRefDeliverablesForm, db: DBSession):
    """Main handler for initializing reference deliverables"""
    try:
        # Load configuration
        config_data = await load_ref_deliverables_config()
        
        deliverables_created = 0
        details = []
        
        # Process each reference deliverable
        reference_deliverables = config_data.get("reference_deliverables", [])
        
        for deliverable_config in reference_deliverables:
            try:
                result = await create_deliverable_from_config(db, deliverable_config)
                
                deliverables_created += 1
                details.append(result)
                
            except Exception as e:
                logger.error(f"Error creating deliverable '{deliverable_config.get('deliverable_name', 'unknown')}': {str(e)}")
                details.append({
                    "deliverable_name": deliverable_config.get("deliverable_name", "unknown"),
                    "deliverable_uq_id": deliverable_config.get("deliverable_uq_id", "unknown"),
                    "action": "failed",
                    "error": str(e)
                })
        
        # Commit all changes
        await db.commit()
        
        # Prepare response
        if deliverables_created > 0:
            message = f"Successfully initialized {deliverables_created} reference deliverable(s)"
        else:
            message = "No reference deliverables were processed"
        
        response = RefDeliverablesInitResponse(
            deliverables_created=deliverables_created,
            message=message,
            details=details
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error initializing reference deliverables: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing reference deliverables: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test initialization
    request = InitializeRefDeliverablesForm()
    result = test_handler(handler, request, stage='dev')
    print("=== Initialize Reference Deliverables ===")
    print(result)
