"""
Handler: Initialize Reference Modules
Initialize reference module definitions from JSON configuration
"""

import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.reference_tables import RefModules
from sqlalchemy.dialects.postgresql import insert

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeRefModulesForm(BaseModel):
    """Request model for initializing reference modules"""
    pass


async def load_ref_modules_config() -> Dict[str, Any]:
    """Load reference modules configuration from JSON file"""
    try:
        current_dir = Path(__file__).parent
        config_file = current_dir / "ref_modules_init.json"
        
        with open(config_file, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded reference modules configuration from {config_file}")
        return config_data
    
    except FileNotFoundError:
        logger.error(f"Reference modules configuration file not found: {config_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in reference modules configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading reference modules configuration: {str(e)}")
        raise


async def handler(form: InitializeRefModulesForm, db: DBSession):
    """Initialize reference modules from configuration"""
    try:
        # Load configuration
        config_data = await load_ref_modules_config()
        
        modules_created = 0
        details = []
        
        # Process each reference module
        reference_modules = config_data.get("reference_modules", [])
        
        for module_config in reference_modules:
            try:
                module_uq_id = module_config["module_uq_id"]
                module_name = module_config["module_name"]
                
                # Create module dict
                new_module_dict = {
                    "module_uq_id": module_uq_id,
                    "name": module_name,
                    "description": module_config.get("description"),
                    "sequence_order": module_config.get("sequence_order")
                }

                # Upsert: insert or update on conflict
                insert_stmt = insert(RefModules).values(new_module_dict).on_conflict_do_update(
                    index_elements=['module_uq_id'],
                    set_=new_module_dict
                )
                await db.execute(insert_stmt)
                await db.flush()

                logger.info(f"Upserted reference module '{module_name}' ({module_uq_id})")
                
                modules_created += 1
                details.append({
                    "module_uq_id": module_uq_id,
                    "module_name": module_name,
                    "sequence_order": module_config.get("sequence_order")
                })
                
            except Exception as e:
                logger.error(f"Error creating module '{module_config.get('module_name', 'unknown')}': {str(e)}")
                details.append({
                    "module_name": module_config.get("module_name", "unknown"),
                    "module_uq_id": module_config.get("module_uq_id", "unknown"),
                    "action": "failed",
                    "error": str(e)
                })
        
        # Commit all changes
        await db.commit()
        
        # Query and log sorted data
        from sqlalchemy import select
        result = await db.execute(
            select(RefModules).order_by(RefModules.sequence_order, RefModules.module_uq_id)
        )
        sorted_modules = result.scalars().all()
        logger.info("=== Sorted Reference Modules ===")
        for module in sorted_modules:
            logger.info(f"  {module.sequence_order}: {module.module_uq_id} - {module.name}")
        
        # Determine status based on results
        total_modules = len(reference_modules)
        failed_count = sum(1 for d in details if d.get("action") == "failed")
        
        if modules_created == 0 and failed_count > 0:
            # All failed
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Failed to initialize any reference modules. All {total_modules} module(s) failed.",
                data={
                    "modules_created": modules_created,
                    "details": details
                }
            )
        elif modules_created > 0 and failed_count > 0:
            # Partial success
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message=f"Partially initialized reference modules: {modules_created} succeeded, {failed_count} failed out of {total_modules} total",
                data={
                    "modules_created": modules_created,
                    "details": details
                }
            )
        else:
            # All succeeded
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message=f"Successfully initialized {modules_created} reference module(s)",
                data={
                    "modules_created": modules_created,
                    "details": details
                }
            )
        
        
    except Exception as e:
        logger.error(f"Error initializing reference modules: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing reference modules: {str(e)}",
            data=None
        )


# Test function
async def test_initialize_ref_modules(db: DBSession):
    """Test reference modules initialization"""
    form = InitializeRefModulesForm()
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = InitializeRefModulesForm()
    result = test_handler(handler, request, stage='dev', db='t')
    print("=== Initialize Reference Modules ===")
    print(result)
