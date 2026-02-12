"""
Handler: Initialize Reference Sections
Initialize reference section definitions from JSON configuration
"""

import json
import logging
from typing import Dict, Any, List
from pathlib import Path
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.reference_tables import RefSections
from common.sqlalchemy_models.my_trials._main.enum import DeliverableType, SectionType
from sqlalchemy.dialects.postgresql import insert

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeRefSectionsForm(BaseModel):
    """Request model for initializing reference sections"""
    pass


async def load_ref_sections_config() -> Dict[str, Any]:
    """Load reference sections configuration from JSON file"""
    try:
        current_dir = Path(__file__).parent
        config_file = current_dir / "ref_sections_init.json"
        
        with open(config_file, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded reference sections configuration from {config_file}")
        return config_data
    
    except FileNotFoundError:
        logger.error(f"Reference sections configuration file not found: {config_file}")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in reference sections configuration: {str(e)}")
        raise
    except Exception as e:
        logger.error(f"Error loading reference sections configuration: {str(e)}")
        raise


async def handler(form: InitializeRefSectionsForm, db: DBSession):
    """Initialize reference sections from configuration"""
    try:
        # Load configuration
        config_data = await load_ref_sections_config()
        
        sections_created = 0
        details = []
        
        # Process each reference section
        reference_sections = config_data.get("reference_sections", [])
        
        for section_config in reference_sections:
            try:
                deliverable_uq_id_str = section_config["deliverable_uq_id"]
                section_type_str = section_config["section_type"]
                title = section_config["title"]
                
                # Validate enums
                try:
                    deliverable_type_enum = DeliverableType(deliverable_uq_id_str)
                    section_type_enum = SectionType(section_type_str)
                except ValueError as e:
                    raise ValueError(f"Invalid enum value: {str(e)}")
                
                # Create section dict
                new_section_dict = {
                    "deliverable_uq_id": deliverable_type_enum,
                    "section_type": section_type_enum,
                    "section_number": section_config.get("section_number"),
                    "title": title,
                    "description": section_config.get("description"),
                    "is_virtual": section_config.get("is_virtual", False),
                    "auto_initialize": section_config.get("auto_initialize", False),
                    "sequence_order": section_config.get("sequence_order")
                }

                # Upsert: insert or update on conflict
                insert_stmt = insert(RefSections).values(new_section_dict).on_conflict_do_update(
                    index_elements=['deliverable_uq_id', 'section_type'],
                    set_=new_section_dict
                )
                await db.execute(insert_stmt)
                await db.flush()

                logger.info(f"Upserted reference section '{title}' ({deliverable_uq_id_str}/{section_type_str})")
                
                sections_created += 1
                details.append({
                    "deliverable_uq_id": deliverable_uq_id_str,
                    "section_type": section_type_str,
                    "title": title,
                    "is_virtual": section_config.get("is_virtual", False),
                    "auto_initialize": section_config.get("auto_initialize", False)
                })
                
            except Exception as e:
                logger.error(f"Error creating section '{section_config.get('title', 'unknown')}': {str(e)}")
                details.append({
                    "title": section_config.get("title", "unknown"),
                    "deliverable_uq_id": section_config.get("deliverable_uq_id", "unknown"),
                    "section_type": section_config.get("section_type", "unknown"),
                    "action": "failed",
                    "error": str(e)
                })
        
        # Commit all changes
        await db.commit()
        
        message = f"Successfully initialized {sections_created} reference section(s)"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data={
                "sections_created": sections_created,
                "details": details
            }
        )
        
    except Exception as e:
        logger.error(f"Error initializing reference sections: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error initializing reference sections: {str(e)}",
            data=None
        )


# Test function
async def test_initialize_ref_sections(db: DBSession):
    """Test reference sections initialization"""
    form = InitializeRefSectionsForm()
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = InitializeRefSectionsForm()
    result = test_handler(handler, request, stage='dev')
    print("=== Initialize Reference Sections ===")
    print(result)
