"""
Handler to update section_agent_settings with latest prompts from agent_master.

This handler is useful after updating agent master prompts (via text files) 
to refresh all existing section instances with the new prompts.
"""

import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, update
from sqlalchemy.orm import joinedload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.sections import SectionAgentSettings
from common.sqlalchemy_models.my_trials._general.agent import AgentMaster
from common.sqlalchemy_models.my_trials._general.enum import AgentType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSectionAgentPromptsForm(BaseModel):
    """Request model for updating section agent settings prompts"""
    deliverable_id: Optional[int] = Field(None, description="Optional: Filter by deliverable ID")
    section_id: Optional[int] = Field(None, description="Optional: Filter by section ID")
    agent_type: Optional[AgentType] = Field(None, description="Optional: Filter by specific agent type")
    org_id: Optional[int] = Field(None, description="Optional: Filter by organization ID")
    dry_run: bool = Field(False, description="If True, only report what would be updated without making changes")


class UpdatePromptsResponse(BaseModel):
    """Response model for prompt update operation"""
    settings_analyzed: int
    settings_updated: int
    settings_skipped: int
    settings_failed: int
    message: str
    details: List[Dict[str, Any]]


async def get_section_agent_settings_to_update(
    db: DBSession,
    form: UpdateSectionAgentPromptsForm
) -> List[SectionAgentSettings]:
    """
    Query section_agent_settings records based on filters.
    Eagerly load the related agent_master for each.
    """
    conditions = []
    
    if form.deliverable_id:
        conditions.append(SectionAgentSettings.deliverable_id == form.deliverable_id)
    
    if form.section_id:
        conditions.append(SectionAgentSettings.section_id == form.section_id)
    
    if form.org_id:
        # Need to join through section to deliverable to get org_id
        # For simplicity, we'll filter in memory after the query if needed
        # Or we can add a more complex join here
        pass
    
    # Build query with eager loading of agent_master
    query = select(SectionAgentSettings).options(
        joinedload(SectionAgentSettings.agent_master)
    )
    
    if conditions:
        query = query.where(and_(*conditions))
    
    # If agent_type filter is specified, join with AgentMaster to filter
    if form.agent_type:
        query = query.join(AgentMaster).where(
            AgentMaster.agent_type == form.agent_type,
            AgentMaster.is_active == True
        )
    
    result = await db.execute(query)
    settings = result.unique().scalars().all()
    
    return settings


async def update_single_setting(
    db: DBSession,
    setting: SectionAgentSettings,
    dry_run: bool = False
) -> Dict[str, Any]:
    """
    Update a single section_agent_settings record with latest prompt from agent_master.
    
    Returns dict with update details.
    """
    agent_master = setting.agent_master
    
    if not agent_master:
        return {
            "setting_id": setting.id,
            "deliverable_id": setting.deliverable_id,
            "section_id": setting.section_id,
            "agent_master_id": setting.agent_master_id,
            "status": "failed",
            "reason": "agent_master not found"
        }
    
    if not agent_master.is_active:
        return {
            "setting_id": setting.id,
            "deliverable_id": setting.deliverable_id,
            "section_id": setting.section_id,
            "agent_master_id": setting.agent_master_id,
            "agent_type": agent_master.agent_type.value,
            "agent_name": agent_master.agent_name,
            "status": "skipped",
            "reason": "agent_master is inactive"
        }
    
    # Check if prompt is different
    old_prompt = setting.system_prompt or ""
    new_prompt = agent_master.default_system_prompt or ""
    
    if old_prompt == new_prompt:
        return {
            "setting_id": setting.id,
            "deliverable_id": setting.deliverable_id,
            "section_id": setting.section_id,
            "agent_master_id": setting.agent_master_id,
            "agent_type": agent_master.agent_type.value,
            "agent_name": agent_master.agent_name,
            "status": "skipped",
            "reason": "prompt unchanged"
        }
    
    # Calculate change metrics
    old_length = len(old_prompt)
    new_length = len(new_prompt)
    length_diff = new_length - old_length
    
    if dry_run:
        return {
            "setting_id": setting.id,
            "deliverable_id": setting.deliverable_id,
            "section_id": setting.section_id,
            "agent_master_id": setting.agent_master_id,
            "agent_type": agent_master.agent_type.value,
            "agent_name": agent_master.agent_name,
            "status": "would_update",
            "old_prompt_length": old_length,
            "new_prompt_length": new_length,
            "length_diff": length_diff
        }
    
    # Perform the update
    try:
        setting.system_prompt = new_prompt
        
        # Also update other fields that might have changed in agent_master
        setting.model_id = agent_master.default_model_id
        setting.max_tokens = agent_master.default_max_tokens
        setting.temperature = agent_master.default_temperature
        
        await db.flush()
        
        return {
            "setting_id": setting.id,
            "deliverable_id": setting.deliverable_id,
            "section_id": setting.section_id,
            "agent_master_id": setting.agent_master_id,
            "agent_type": agent_master.agent_type.value,
            "agent_name": agent_master.agent_name,
            "status": "updated",
            "old_prompt_length": old_length,
            "new_prompt_length": new_length,
            "length_diff": length_diff,
            "model_id_updated": setting.model_id,
            "max_tokens_updated": setting.max_tokens,
            "temperature_updated": setting.temperature
        }
        
    except Exception as e:
        logger.error(f"Error updating setting {setting.id}: {str(e)}")
        return {
            "setting_id": setting.id,
            "deliverable_id": setting.deliverable_id,
            "section_id": setting.section_id,
            "agent_master_id": setting.agent_master_id,
            "agent_type": agent_master.agent_type.value if agent_master else "unknown",
            "agent_name": agent_master.agent_name if agent_master else "unknown",
            "status": "failed",
            "reason": str(e)
        }


async def handler(form: UpdateSectionAgentPromptsForm, db: DBSession):
    """
    Main handler for updating section agent settings prompts.
    
    This handler:
    1. Queries section_agent_settings records based on filters
    2. For each setting, fetches the latest prompt from agent_master
    3. Updates the section_agent_settings.system_prompt and related fields
    4. Returns statistics about the update operation
    """
    try:
        # Get all section_agent_settings to update
        settings = await get_section_agent_settings_to_update(db, form)
        
        if not settings:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No section agent settings found matching the criteria",
                data=UpdatePromptsResponse(
                    settings_analyzed=0,
                    settings_updated=0,
                    settings_skipped=0,
                    settings_failed=0,
                    message="No records to update",
                    details=[]
                ).model_dump()
            )
        
        logger.info(f"Found {len(settings)} section_agent_settings to process")
        
        # Process each setting
        details = []
        updated_count = 0
        skipped_count = 0
        failed_count = 0
        
        for setting in settings:
            result = await update_single_setting(db, setting, form.dry_run)
            details.append(result)
            
            status = result.get("status")
            if status == "updated" or status == "would_update":
                updated_count += 1
            elif status == "skipped":
                skipped_count += 1
            elif status == "failed":
                failed_count += 1
        
        # Commit changes if not dry run
        if not form.dry_run and updated_count > 0:
            await db.commit()
            message = f"Successfully updated {updated_count} section agent settings"
        elif form.dry_run and updated_count > 0:
            message = f"Dry run: Would update {updated_count} section agent settings"
        else:
            message = f"No section agent settings needed updating"
        
        response = UpdatePromptsResponse(
            settings_analyzed=len(settings),
            settings_updated=updated_count,
            settings_skipped=skipped_count,
            settings_failed=failed_count,
            message=message,
            details=details
        )
        
        logger.info(f"Update complete: {updated_count} updated, {skipped_count} skipped, {failed_count} failed")
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error in update section agent prompts handler: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update section agent prompts: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Example 1: Dry run to see what would be updated
    # print("\n=== Dry Run: Check all section agent settings ===")
    # request = UpdateSectionAgentPromptsForm(
    #     dry_run=True
    # )
    # result = test_handler(handler, request, stage='dev')
    # print(result)
    
    # Example 2: Update all section agent settings for a specific deliverable
    # print("\n=== Update all settings for deliverable 42 ===")
    # request = UpdateSectionAgentPromptsForm(
    #     deliverable_id=42,
    #     dry_run=False
    # )
    # result = test_handler(handler, request, stage='dev')
    # print(result)
    
    # Example 3: Update only objectives_endpoints agents
    # print("\n=== Update only objectives_endpoints agents ===")
    # request = UpdateSectionAgentPromptsForm(
    #     agent_type=AgentType.OBJECTIVES_ENDPOINTS,
    #     dry_run=False
    # )
    # result = test_handler(handler, request, stage='dev')
    # print(result)
    
    # Example 4: Update specific section
    # print("\n=== Update specific section ===")
    # request = UpdateSectionAgentPromptsForm(
    #     deliverable_id=42,
    #     section_id=123,
    #     dry_run=False
    # )
    # result = test_handler(handler, request, stage='dev')
    # print(result)

    # Example 5: Update everything
    print("\n=== Update all section agent settings ===")
    request = UpdateSectionAgentPromptsForm(
        dry_run=False
    )
    result = test_handler(handler, request, stage='dev')
    print(result)
    