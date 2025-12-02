import logging
from typing import Optional, Dict, Any, List
from pathlib import Path
import json
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.utils.util_user_permissions import check_kitsa_admin_status
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import WorkflowDefinition, WorkflowStage, WorkflowStageInstance
from common.sqlalchemy_models.my_trials._general.enum import SectionType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


async def load_sections_config(deliverable_uq_id: str) -> Dict[str, Any]:
    """Load sections configuration from JSON file based on deliverable type"""
    try:
        # Get the project root and navigate to sections/initialize directory
        # Current file: src-backend-app/my_trials/_general/deliverables/handler_*.py
        # Target: src-backend-app/my_trials/sections/initialize/
        current_file = Path(__file__)
        sections_init_dir = current_file.parent.parent.parent / "sections" / "initialize"
        
        # Determine which config file to load based on deliverable type
        if deliverable_uq_id == "full_protocol":
            config_file = sections_init_dir / "sections_init_protocol.json"
        elif deliverable_uq_id == "clinical_study_report":
            config_file = sections_init_dir / "sections_init_csr.json"
        else:
            # For other deliverable types, return empty config (no sections defined)
            logger.info(f"No section config for deliverable type: {deliverable_uq_id}")
            return {"section_definitions": []}
        
        with open(config_file, 'r') as f:
            config_data = json.load(f)
        
        logger.info(f"Loaded sections configuration from {config_file} for deliverable type {deliverable_uq_id}")
        return config_data
    
    except FileNotFoundError:
        logger.warning(f"Sections configuration file not found: {config_file}")
        return {"section_definitions": []}
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in sections configuration: {str(e)}")
        return {"section_definitions": []}
    except Exception as e:
        logger.error(f"Error loading sections configuration: {str(e)}")
        return {"section_definitions": []}


def get_section_definition(config_data: Dict[str, Any], section_type: SectionType) -> Optional[Dict[str, Any]]:
    """Get section definition from config"""
    section_definitions = config_data.get("section_definitions", [])
    for definition in section_definitions:
        if definition["section_type"] == section_type.value:
            return definition
    return None


class UpdateDeliverableWorkflowForm(BaseModel):
    """Request model for updating workflow definition for a deliverable"""
    user_id: int = Field(..., description="ID of the user making the update")
    org_id: int = Field(..., description="Organization ID")
    deliverable_id: int = Field(..., description="Deliverable ID to update workflow for")
    workflow_definition_id: int = Field(..., description="New workflow definition ID to assign")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "deliverable_id": 42,
                "workflow_definition_id": 1
            }
        }
    }


async def handler(form: UpdateDeliverableWorkflowForm, db: DBSession):
    """
    Update workflow_definition_id for a deliverable and reinitialize workflow stage instances
    for all its sections.
    
    Steps:
    1. Verify deliverable exists
    2. Verify new workflow definition exists and is active
    3. Update deliverable's workflow_definition_id
    4. Delete existing WorkflowStageInstance records for all sections
    5. Create new WorkflowStageInstance records based on new workflow definition
    """
    try:        
        # Check permissions
        if not check_kitsa_admin_status(form.user_id, db):
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Permission denied: User is not a Kitsa admin",
                data=None
            )

        # Step 1: Verify deliverable exists
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id
        )
        deliverable_result = await db.execute(deliverable_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found",
                data=None
            )
        
        # Step 2: Verify new workflow definition exists and is active
        workflow_query = select(WorkflowDefinition).where(
            WorkflowDefinition.id == form.workflow_definition_id,
            WorkflowDefinition.is_active == True
        )
        workflow_result = await db.execute(workflow_query)
        workflow = workflow_result.scalar_one_or_none()
        
        if not workflow:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Workflow definition with ID {form.workflow_definition_id} not found or not active",
                data=None
            )
        
        # Get workflow stages for the new workflow
        stages_query = select(WorkflowStage).where(
            WorkflowStage.workflow_definition_id == form.workflow_definition_id
        ).order_by(WorkflowStage.stage_order)
        stages_result = await db.execute(stages_query)
        workflow_stages = stages_result.scalars().all()
        
        if not workflow_stages:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"No workflow stages found for workflow definition {form.workflow_definition_id}",
                data=None
            )
        
        # Step 3: Get all sections for this deliverable
        sections_query = select(SectionList).where(
            SectionList.deliverable_id == form.deliverable_id
        )
        sections_result = await db.execute(sections_query)
        sections = sections_result.scalars().all()
        
        # Step 3b: Load section config to determine which sections are virtual
        deliverable_uq_id = deliverable.deliverable_uq_id.value
        config_data = await load_sections_config(deliverable_uq_id)
        
        # Build a set of virtual section types from config
        virtual_section_types = set()
        for section_def in config_data.get("section_definitions", []):
            if section_def.get("is_virtual", False):
                try:
                    virtual_section_types.add(SectionType(section_def["section_type"]))
                except ValueError:
                    continue
        
        # Filter out virtual sections - only content sections need workflow instances
        content_sections = [s for s in sections if s.section_type not in virtual_section_types]
        
        logger.info(f"Found {len(sections)} total sections, {len(content_sections)} content sections (non-virtual)")
        
        # Step 4: Delete existing WorkflowStageInstance records for all sections
        # (Clean up any that might exist for virtual sections too)
        if sections:
            section_ids = [s.id for s in sections]
            delete_instances_stmt = delete(WorkflowStageInstance).where(
                WorkflowStageInstance.deliverable_id == form.deliverable_id,
                WorkflowStageInstance.section_id.in_(section_ids)
            )
            delete_result = await db.execute(delete_instances_stmt)
            deleted_count = delete_result.rowcount
            logger.info(f"Deleted {deleted_count} existing workflow stage instances")
        else:
            deleted_count = 0
        
        # Step 5: Update deliverable's workflow_definition_id
        old_workflow_id = deliverable.workflow_definition_id
        deliverable.workflow_definition_id = form.workflow_definition_id
        
        # Step 6: Create new WorkflowStageInstance records ONLY for content sections
        # Virtual sections (knowledge_base, general_chat, etc.) don't need workflows
        created_count = 0
        for section in content_sections:
            for stage in workflow_stages:
                new_instance = WorkflowStageInstance(
                    deliverable_id=form.deliverable_id,
                    section_id=section.id,
                    workflow_stage_id=stage.id,
                    is_current=False,  # Will be set by workflow logic
                    is_editable=stage.is_editable_default if hasattr(stage, 'is_editable_default') else True,
                    org_id=form.org_id
                )
                db.add(new_instance)
                created_count += 1
        
        # Commit all changes
        await db.commit()
        await db.refresh(deliverable)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Workflow definition updated successfully. Deleted {deleted_count} old instances, created {created_count} new instances for {len(content_sections)} content sections.",
            data={
                "deliverable_id": deliverable.id,
                "deliverable_name": deliverable.name,
                "old_workflow_definition_id": old_workflow_id,
                "new_workflow_definition_id": deliverable.workflow_definition_id,
                "workflow_name": workflow.workflow_name,
                "total_sections": len(sections),
                "content_sections": len(content_sections),
                "virtual_sections": len(sections) - len(content_sections),
                "instances_deleted": deleted_count,
                "instances_created": created_count,
                "stages": [
                    {
                        "id": stage.id,
                        "name": stage.stage_name,
                        "order": stage.stage_order
                    }
                    for stage in workflow_stages
                ]
            }
        )
        
    except Exception as e:
        logger.error(f"Error updating deliverable workflow: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating deliverable workflow: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Test updating workflow for deliverable 42
    request = UpdateDeliverableWorkflowForm(
        user_id=1,
        org_id=1,
        deliverable_id=42,
        workflow_definition_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
