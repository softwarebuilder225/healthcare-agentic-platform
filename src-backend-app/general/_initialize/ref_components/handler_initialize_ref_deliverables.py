"""
Handler: Initialize Reference Deliverables
Initialize reference deliverable definitions from JSON configuration
"""

import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.reference_tables import RefDeliverables
from common.sqlalchemy_models.my_trials._main.enum import DeliverableType
from sqlalchemy.dialects.postgresql import insert

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeRefDeliverablesForm(BaseModel):
    """Request model for initializing reference deliverables"""
    pass


async def load_ref_deliverables_config() -> Dict[str, Any]:
    """Load reference deliverables configuration from JSON file"""
    try:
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


async def handler(form: InitializeRefDeliverablesForm, db: DBSession):
    """Initialize reference deliverables from configuration"""
    try:
        # Load configuration
        config_data = await load_ref_deliverables_config()
        
        deliverables_created = 0
        details = []
        
        # Process each reference deliverable
        reference_deliverables = config_data.get("reference_deliverables", [])
        
        for deliverable_config in reference_deliverables:
            try:
                deliverable_uq_id_str = deliverable_config["deliverable_uq_id"]
                deliverable_name = deliverable_config["deliverable_name"]
                
                # Validate deliverable_uq_id enum
                try:
                    deliverable_type_enum = DeliverableType(deliverable_uq_id_str)
                except ValueError:
                    raise ValueError(f"Invalid deliverable_uq_id: {deliverable_uq_id_str}")
                
                # Create deliverable dict
                new_deliverable_dict = {
                    "module_uq_id": deliverable_config.get("module_uq_id"),
                    "deliverable_uq_id": deliverable_type_enum,
                    "name": deliverable_name,
                    "description": deliverable_config.get("description"),
                    "stage": deliverable_config.get("regulatory_stage"),
                    "category": deliverable_config.get("category"),
                    "sequence_order": deliverable_config.get("sequence_order"),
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
                
                deliverables_created += 1
                details.append({
                    "deliverable_uq_id": deliverable_uq_id_str,
                    "deliverable_name": deliverable_name,
                    "module_uq_id": deliverable_config.get("module_uq_id"),
                    "regulatory_stage": deliverable_config.get("regulatory_stage"),
                    "category": deliverable_config.get("category")
                })
                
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
        
        message = f"Successfully initialized {deliverables_created} reference deliverable(s)"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data={
                "deliverables_created": deliverables_created,
                "details": details
            }
        )
        
    except Exception as e:
        logger.error(f"Error initializing reference deliverables: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing reference deliverables: {str(e)}",
            data=None
        )


# Test function
async def test_initialize_ref_deliverables(db: DBSession):
    """Test reference deliverables initialization"""
    form = InitializeRefDeliverablesForm()
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = InitializeRefDeliverablesForm()
    result = test_handler(handler, request, stage='dev')
    print("=== Initialize Reference Deliverables ===")
    print(result)
