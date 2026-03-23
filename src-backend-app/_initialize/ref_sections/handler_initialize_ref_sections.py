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
from common.sqlalchemy_models.my_trials._main.enum import SectionType
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import select

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class InitializeRefSectionsForm(BaseModel):
    """Request model for initializing reference sections"""
    pass


async def load_virtual_sections_config() -> list:
    """Load virtual sections configuration from JSON file"""
    current_dir = Path(__file__).parent
    config_file = current_dir / "ref_sections_virtual_init.json"
    
    if not config_file.exists():
        logger.warning(f"Virtual sections configuration file not found: {config_file}")
        return []
    
    with open(config_file, 'r', encoding='utf-8') as f:
        config_data = json.load(f)
    
    virtual_sections = config_data.get("virtual_sections", [])
    logger.info(f"Loaded {len(virtual_sections)} virtual sections from {config_file.name}")
    return virtual_sections


async def load_ref_sections_config() -> Dict[str, Any]:
    """Load reference sections configuration from JSON files"""
    try:
        current_dir = Path(__file__).parent
        config_files = [
            current_dir / "ref_sections_protocol_init.json",
            current_dir / "ref_sections_csr_init.json"
        ]
        
        all_sections = []
        
        for config_file in config_files:
            if config_file.exists():
                with open(config_file, 'r', encoding='utf-8') as f:
                    config_data = json.load(f)
                    sections = config_data.get("reference_sections", [])
                    all_sections.extend(sections)
                    logger.info(f"Loaded {len(sections)} sections from {config_file.name}")
        
        if not all_sections:
            raise FileNotFoundError("No reference sections configuration files found")
        
        return {"reference_sections": all_sections}
    
    except FileNotFoundError as e:
        logger.error(f"Reference sections configuration file not found: {str(e)}")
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
        # Load deliverable-specific configuration
        config_data = await load_ref_sections_config()
        static_sections = config_data.get("reference_sections", [])

        # Load virtual sections (stored once per module with deliverable_uq_id="__all__")
        virtual_section_defs = await load_virtual_sections_config()
        virtual_sections = [
            {
                "section_uq_id": vs.get("section_uq_id", f"{vs['module_uq_id']}_{vs['section_type']}"),
                "module_uq_id": vs["module_uq_id"],
                "deliverable_uq_id": "__all__",
                "applicable_deliverables": vs.get("applicable_deliverables"),
                "agent_id": vs.get("agent_id"),
                "section_type": vs["section_type"],
                "section_number": vs.get("section_number"),
                "title": vs.get("title"),
                "description": vs.get("description"),
                "is_virtual": vs.get("is_virtual", True),
                "auto_initialize": vs.get("auto_initialize", True),
                "sequence_order": vs.get("sequence_order"),
            }
            for vs in virtual_section_defs
        ]
        reference_sections = static_sections + virtual_sections
        logger.info(f"Processing {len(reference_sections)} sections ({len(static_sections)} static + {len(virtual_sections)} virtual)")
        
        sections_created = 0
        details = []
        
        # Process each reference section
        for section_config in reference_sections:
            try:
                section_uq_id = section_config["section_uq_id"]
                deliverable_uq_id_str = section_config.get("deliverable_uq_id")
                section_type_str = section_config["section_type"]
                title = section_config["title"]
                
                # Validate section_type enum
                try:
                    section_type_enum = SectionType(section_type_str)
                except ValueError as e:
                    raise ValueError(f"Invalid section_type enum value: {str(e)}")
                
                # Create section dict
                new_section_dict = {
                    "section_uq_id": section_uq_id,
                    "module_uq_id": section_config.get("module_uq_id"),
                    "deliverable_uq_id": deliverable_uq_id_str,
                    "applicable_deliverables": section_config.get("applicable_deliverables"),
                    "agent_id": section_config.get("agent_id"),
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
                    index_elements=['section_uq_id'],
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
        
        # Query and log sorted data
        from sqlalchemy import select
        result = await db.execute(
            select(RefSections).order_by(RefSections.module_uq_id, RefSections.deliverable_uq_id, RefSections.sequence_order, RefSections.section_uq_id)
        )
        sorted_sections = result.scalars().all()
        logger.info("=== Sorted Reference Sections ===")
        for section in sorted_sections:
            logger.info(f"  {section.module_uq_id}/{section.deliverable_uq_id}/{section.sequence_order}: {section.section_uq_id} - {section.title}")
        
        # Determine status based on results
        total_sections = len(reference_sections)
        failed_count = sum(1 for d in details if d.get("action") == "failed")
        
        if sections_created == 0 and failed_count > 0:
            # All failed
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Failed to initialize any reference sections. All {total_sections} section(s) failed.",
                data={
                    "sections_created": sections_created,
                    "details": details
                }
            )
        elif sections_created > 0 and failed_count > 0:
            # Partial success
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message=f"Partially initialized reference sections: {sections_created} succeeded, {failed_count} failed out of {total_sections} total",
                data={
                    "sections_created": sections_created,
                    "details": details
                }
            )
        else:
            # All succeeded
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message=f"Successfully initialized {sections_created} reference section(s)",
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
    result = test_handler(handler, request, stage='dev', db='t')
    print("=== Initialize Reference Sections ===")
    print(result)
